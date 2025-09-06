from flask import Flask, jsonify, send_from_directory, render_template, request
from flask_socketio import SocketIO, emit
from pymongo import MongoClient, GEOSPHERE
from redis import Redis
import os, json
from datetime import datetime
from threading import Thread
import time

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")  # enable WebSocket

# ---- FILE ROUTES DIR ----
ROUTES_DIR = os.path.join(os.path.dirname(__file__), "bus_routes")

# ---- MongoDB ----
client = MongoClient("mongodb+srv://root:wTTRKeDBQKLe1Lx2@cluster0.7lw512n.mongodb.net/?retryWrites=true&w=majority")
db = client["BusTracker"]
stops_collection = db["bus_stop"] 
stop_buses = db["stop_buses"]
bus_tracking_col = db["bus_tracking"]
bus_tracking_col.create_index([("location", GEOSPHERE)])

# Redis for caching
r = Redis(host='localhost', port=6379, db=1)


# ---------- helpers ----------
def load_route_coords(bus_no):
    filename = f"route{bus_no}.json"
    path = os.path.join(ROUTES_DIR, filename)
    if not os.path.exists(path):
        return None, ("Route not found", 404)

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    coords = data.get("route") or (data.get("shape") or {}).get("geometry", {}).get("coordinates")
    if not coords:
        return None, ("No coordinates found", 400)

    # flatten MultiLineString if needed
    if isinstance(coords[0][0], list):
        coords = [pt for line in coords for pt in line]

    clean = []
    for c in coords:
        if isinstance(c, (list, tuple)) and len(c) == 2:
            try:
                lon, lat = float(c[0]), float(c[1])
                clean.append([lon, lat])
            except:
                pass

    if not clean:
        return None, ("No valid coordinates", 400)

    return {"raw": data, "coords_lonlat": clean}, None

#update every 3 s
def emit_bus_updates(sid, bus_no, stop_coords):
    while True:
        nearest_bus = list(bus_tracking_col.aggregate([
            {
                "$geoNear": {
                    "near": {"type": "Point", "coordinates": stop_coords},
                    "distanceField": "dist.calculated",
                    "spherical": True,
                    "query": {"bus_num": bus_no}
                }
            },
            {"$limit": 1}
        ]))
        if nearest_bus:
            bus = nearest_bus[0]
            payload = {
                "bus_num": bus.get("bus_num"),
                "location": bus.get("location"),
                "last_update": bus.get("last_update").timestamp() if bus.get("last_update") else None
            }
            socketio.emit("bus_update", payload, room=sid)
        time.sleep(3)  # emit every 3 seconds


# ---------- routes ----------

@app.route("/")
def serve_index():
    return render_template("homePage112.html") 

@app.route("/get_bustStop")
def get_bustStop():
    bus_stops = list(stops_collection.find({}, {"_id": 0, "id": 1, "name_en": 1, "name_mm": 1}))
    seen = set()
    unique_stops = []
    for stop in bus_stops:
        if stop['name_en'] not in seen:
            seen.add(stop['name_en'])
            unique_stops.append(stop)
    bus_stops = sorted(unique_stops, key=lambda x: x['name_en'])
    return render_template("busStopSelector.html", bus_stops=bus_stops)

@app.route("/get_services/<int:bus_stop_id>")
def get_services(bus_stop_id):
    bus_stop = stop_buses.find_one(
        {"bus_stop_id": bus_stop_id}, 
        {"_id": 0, "service_names": 1, "bus_stop_id": 1, "service_count": 1}
    )
    if bus_stop:
        names = bus_stop.get("service_names", "")
        count = bus_stop.get("service_count", 0)
        services = [n.strip() for n in names.split(",")] if count > 1 else [names.strip()] if names else []
        return jsonify({"bus_stop_id": bus_stop.get("bus_stop_id"), "services": services})
    return jsonify({"error": "Bus stop not found"}), 404

@app.route("/map_route")
def map_route():
    bus_no  = request.args.get("bus")
    stop_id = request.args.get("stop_id")
    if not bus_no or not stop_id:
        return "Bus number or stop ID missing", 400
    return render_template("actual_route.html", bus_no=bus_no, stop_id=stop_id)

@app.route("/api/route/<bus_no>")
def api_route(bus_no):
    loaded, err = load_route_coords(bus_no)
    if err:
        msg, code = err
        return jsonify({"error": msg}), code
    data = loaded["raw"]
    if "route" not in data:
        data = dict(data)
        data["route"] = loaded["coords_lonlat"]
    return jsonify(data)

@app.get("/api/route/<bus_no>/stops")
def api_route_stops(bus_no):
    selected_stop_id = request.args.get("selected_stop_id")
    route_path = os.path.join(ROUTES_DIR, f"route{bus_no}.json")
    if not os.path.exists(route_path):
        return jsonify({"error": f"route{bus_no}.json not found"}), 404

    with open(route_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    stop_ids = data.get("stops", [])
    cursor = stops_collection.find({"id": {"$in": stop_ids}}, 
                                   {"id": 1, "lat": 1, "lng": 1, "name_en": 1, "name_mm": 1, "road_en": 1, "road_mm": 1})
    candidates = list(cursor)

    seen_names = set()
    unique_stops = []
    for s in candidates:
        stop_name = s.get("name_en")
        if not stop_name or stop_name in seen_names: 
            continue
        seen_names.add(stop_name)
        try:
            lat, lng = float(s["lat"]), float(s["lng"])
        except:
            continue
        unique_stops.append({
            "id": s.get("id"),
            "name_en": s.get("name_en") or "",
            "name_mm": s.get("name_mm") or "",
            "road_en": s.get("road_en") or "",
            "coordinates": [lng, lat],
            "selected": str(s.get("id")) == str(selected_stop_id)
        })
    return jsonify(unique_stops)


# ---------- WebSocket events ----------

@socketio.on("join_bus_channel")
def handle_join(data):
    bus_no = data.get("bus_no")
    stop_id = data.get("stop_id")

    print(bus_no)
    if not bus_no or not stop_id:
        emit("bus_update", {"error": "Missing bus_no or stop_id"})
        return

    # Query nearest bus once
    stop = stops_collection.find_one({"id": int(stop_id)})
    if not stop:
        emit("bus_update", {"error": "Stop not found"})
        return

    stop_coords = [float(stop["lng"]), float(stop["lat"])]
    Thread(target=emit_bus_updates, args=(request.sid, bus_no, stop_coords), daemon=True).start()
    nearest_bus = list(bus_tracking_col.aggregate([
        {
            "$geoNear": {
                "near": {"type": "Point", "coordinates": stop_coords},
                "distanceField": "dist.calculated",
                "spherical": True,
                "query": {"bus_num": bus_no}
            }
        },
        {"$limit": 1}
    ]))

    if not nearest_bus:
        emit("bus_update", {"error": "No buses found"})
        return

    bus = nearest_bus[0]
    payload = {
        "bus_num": bus.get("bus_num"),
        "location": bus.get("location"),
        "last_update": None
    }
    if bus.get("last_update"):
        payload["last_update"] = bus["last_update"].timestamp()
    
    emit("bus_update", payload)


if __name__ == "__main__":
    socketio.run(app, debug=True)
