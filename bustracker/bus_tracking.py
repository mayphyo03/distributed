from pymongo import MongoClient
import random
from datetime import datetime

# Connect to MongoDB Atlas
client = MongoClient("mongodb+srv://mptmayphyothu78:pLboIk7OXLgwXvBY@cluster0.8ghexct.mongodb.net/")
db = client["bus_tracking"]

bus_stop_col = db["bus_stop"]
bus_info_col = db["bus_info"]
bus_tracking_col = db["bus_tracking"]

# Clear old tracking data
bus_tracking_col.delete_many({})

# Generate simulated bus locations near each stop
for stop in bus_stop_col.find():
    stop_coords = stop["location"]["coordinates"]
    allowed_buses = stop["bus_num"]
    
    for bus_num in allowed_buses:
        # Get all buses from bus_info for this bus line
        buses = list(bus_info_col.find({"bus_num": bus_num}))
        for bus in buses:
            # Assign a random location near the stop (±0.001 degrees)
            lng = stop_coords[0] + random.uniform(-0.001, 0.001)
            lat = stop_coords[1] + random.uniform(-0.001, 0.001)
            
            bus_tracking_col.insert_one({
                "bus_id": bus["bus_id"],
                "bus_num": bus["bus_num"],
                "location": {"type": "Point", "coordinates": [lng, lat]},
                "timestamp": datetime.utcnow()
            })

print("Simulated bus_tracking populated!")
