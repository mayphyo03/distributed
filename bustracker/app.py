from flask import Flask, render_template, request, Response
from pymongo import MongoClient, GEOSPHERE
from bson.json_util import dumps
from datetime import datetime

app = Flask(__name__)

# --- MongoDB connection ---
client = MongoClient(
    "mongodb+srv://mptmayphyothu78:pLboIk7OXLgwXvBY@cluster0.8ghexct.mongodb.net/"
)
db = client["bus_tracking"]
bus_stop_col = db["bus_stop"]
bus_tracking_col = db["bus_tracking"]

# Ensure geospatial indexes
bus_tracking_col.create_index([("location", GEOSPHERE)])
bus_stop_col.create_index([("location", GEOSPHERE)])

# Home page (dropdown of bus stops)
@app.route("/")
def index():
    stops = list(bus_stop_col.find({}, {"bus_stop_id": 1, "bus_stop_name": 1, "_id": 0}))
    return render_template("index.html", stops=stops)

# API to fetch nearest buses
@app.route("/get_buses", methods=["POST"])
def get_buses():
    stop_id = request.form.get("stop_id")
    stop = bus_stop_col.find_one({"bus_stop_id": stop_id})

    if not stop:
        return Response(dumps({"error": "Bus stop not found"}), mimetype="application/json")

    stop_location = stop["location"]["coordinates"]
    allowed_buses = stop["bus_num"]  # assume already a list

    try:
        nearest_buses = list(bus_tracking_col.aggregate([
            {
                "$geoNear": {
                    "near": {"type": "Point", "coordinates": stop_location},
                    "distanceField": "dist.calculated",
                    "spherical": True,
                    "query": {"bus_num": {"$in": allowed_buses}}
                }
            },
            {"$limit": 3}
        ]))
        print("DEBUG: nearest_buses", nearest_buses)
    except Exception as e:
        print("Geo query error:", e)
        return Response(dumps({"error": str(e)}), mimetype="application/json")

    # Store in nearest_buses collection
    temp_collection = db["nearest_buses"]
    temp_collection.delete_many({"stop_id": stop_id})
    for bus in nearest_buses:
        bus["stop_id"] = stop_id
        temp_collection.insert_one(bus)

    return Response(
        dumps({
            "message": f"Nearest buses for stop '{stop['bus_stop_name']}' found and stored in DB!",
            "buses": nearest_buses
        }),
        mimetype="application/json"
    )

if __name__ == "__main__":
    app.run(debug=True)
