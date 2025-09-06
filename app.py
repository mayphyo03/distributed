from flask import Flask, jsonify, send_from_directory, render_template, request
from pymongo import MongoClient
from pymongo import MongoClient, GEOSPHERE
from math import radians, sin, cos, sqrt, atan2
import os, json

app = Flask(__name__)

# ---- FILE ROUTES DIR (e.g. ../bus_routes/route35.json) ----
ROUTES_DIR = os.path.join(os.path.dirname(__file__), "bus_routes")

# ---- MongoDB (Atlas/local) ----
client = MongoClient("mongodb+srv://root:wTTRKeDBQKLe1Lx2@cluster0.7lw512n.mongodb.net/?retryWrites=true&w=majority")
db = client["BusTracker"]
stops_collection = db["bus_stop"] 
stop_buses= db["stop_buses"]

# --- helpers --- (call json file for selected bus no for routes)
def load_route_coords(bus_no):
    """Return route as a flat list of [lon,lat] pairs."""
    filename = f"route{bus_no}.json"        # e.g. route35.json
    path = os.path.join(ROUTES_DIR, filename)
    if not os.path.exists(path):
        return None, ("Route not found", 404)

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # accept either `route: [[lon,lat], ...]` or GeoJSON-ish `shape.geometry.coordinates`
    coords = data.get("route")
    if not coords:
        coords = (data.get("shape") or {}).get("geometry", {}).get("coordinates")

    if not coords or not isinstance(coords, list):
        return None, ("Route data is empty", 400)

    # If MultiLineString: [[[lon,lat],...], ...] -> flatten one level
    if coords and isinstance(coords[0], list) and len(coords[0]) and isinstance(coords[0][0], list) and len(coords[0][0]) == 2:
        # Already [[lon,lat], ...] OR [[[lon,lat],...], ...]
        if isinstance(coords[0][0][0], (int, float)):
            # MultiLineString
            coords = [pt for line in coords for pt in line]

    # Sanity filter: only keep [lon,lat] numeric pairs
    clean = []
    for c in coords:
        if isinstance(c, (list, tuple)) and len(c) == 2:
            lon, lat = c
            try:
                lon = float(lon); lat = float(lat)
                clean.append([lon, lat])
            except Exception:
                pass

    if not clean:
        return None, ("No valid coordinates", 400)

    return {"raw": data, "coords_lonlat": clean}, None



# ---------- routes ----------

#home page
@app.route("/")
def serve_index():
    return render_template("homePage112.html") 
    

#select bus-stop page
@app.route("/get_bustStop")
def get_bustStop():
    bus_stops = list(stops_collection.find({}, {"_id": 0, "id": 1, "name_en": 1, "name_mm": 1}))

    # Remove duplicates based on 'id' and 'name_en'
    seen = set()
    unique_stops = []
    for stop in bus_stops:
        key = (stop['name_en'])
        if key not in seen:
            seen.add(key)
            unique_stops.append(stop)

    #sort
    bus_stops = sorted(unique_stops, key=lambda x: x['name_en'])
    
    return render_template("busStopSelector.html", bus_stops=bus_stops)


#bus stop select tag
@app.route("/get_services/<int:bus_stop_id>")
def get_services(bus_stop_id):
    
    bus_stop = stop_buses.find_one({"bus_stop_id": bus_stop_id}, {"_id": 0, "service_names": 1, "bus_stop_id": 1, "service_count": 1})
    if bus_stop:
        service_names = bus_stop.get("service_names", "")
        service_count = bus_stop.get("service_count", 0)

        # Convert to array
        if service_count > 1:
            services_list = [name.strip() for name in service_names.split(",")]
        else:
            services_list = [service_names.strip()] if service_names else []

        return jsonify({
            "bus_stop_id": bus_stop.get("bus_stop_id"),
            "services": services_list
        })
    else:
        return jsonify({"error": "Bus stop not found"}), 404


#come from select bus-stop page to go map_route.html
@app.route("/map_route")
def map_route():
    bus_no  = request.args.get("bus")
    stop_id = request.args.get("stop_id")
    if not bus_no or not stop_id:
        return "Bus number or stop ID missing", 400
    return render_template("map_route.html", bus_no=bus_no, stop_id=stop_id)  #can change map_route or actual_route


#come from map_route.html for json route
@app.route("/api/route/<bus_no>")
def api_route(bus_no):
    loaded, err = load_route_coords(bus_no)
    if err:
        msg, code = err
        return jsonify({"error": msg}), code
    
    # return the original JSON file plus a convenience 'route' if not present
    data = loaded["raw"]
    if "route" not in data:
        data = dict(data)  # copy
        data["route"] = loaded["coords_lonlat"]  # still lon/lat order
    return jsonify(data)


#come from map_route.html for bus_stops marker
@app.get("/api/route/<bus_no>/stops")
def api_route_stops(bus_no):
    selected_stop_id = request.args.get("selected_stop_id") 

    # load the route<bus_no>.json
    route_path = os.path.join(ROUTES_DIR, f"route{bus_no}.json")
    if not os.path.exists(route_path):
        return jsonify({"error": f"route{bus_no}.json not found"}), 404

    with open(route_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Retrieve the stops IDs from the JSON
    stop_ids = data.get("stops", [])
    if not stop_ids:
        return jsonify({"error": "No stops in route file"}), 400

    print(stop_ids) 

    # query MongoDB to retrieve stop details
    cursor = stops_collection.find({"id": {"$in": stop_ids}}, 
                                   {"id": 1, "lat": 1, "lng": 1, "name_en": 1, "name_mm": 1, "road_en": 1, "road_mm": 1})
    candidates = list(cursor)

    # for stop in candidates:
    #     print(
    #     stop.get("id"),
    #     stop["lat"], 
    #     stop["lng"], 
    #     stop.get("name_en"), 
    #     stop.get("name_mm")
    #       )

    # Make stops unique by name
    for s in cursor:
        lat, lng = s.get("lat"), s.get("lng")
        if lat is None or lng is None:
            continue
        try:
            lat = float(lat)
            lng = float(lng)
        except:
            continue

    # Prepare the output to return //unique stops 
    seen_names=set()
    unique_stops = []
    for s in candidates:
        stop_name = s.get("name_en")
        if not stop_name or stop_name in seen_names:
            continue
        seen_names.add(stop_name)
        
        lat, lng = s.get("lat"), s.get("lng")
        if lat is None or lng is None:
            continue
        try:
            lat = float(lat)
            lng = float(lng)
        except ValueError:
            continue

        unique_stops.append({
        "id": s.get("id"),
        "name_en": s.get("name_en") or "",
        "name_mm": s.get("name_mm") or "",
        "road_en": s.get("road_en") or "",
        "coordinates": [float(s["lng"]), float(s["lat"])],  # [lng, lat]
        "selected": str(s.get("id")) == str(selected_stop_id) # mark the selected stop
        })

        # for stop in unique_stops:
        #     if stop.get("selected") == True:
        #         print(
        #             stop.get("selected"),
        #             stop.get("name_en"),
        #             stop.get("name_mm")
        #         )         
    
    return jsonify(unique_stops)



if __name__ == "__main__":
    app.run(debug=True)
