 ========================= HOW TO USE =========================
  1) No API key needed. Uses Leaflet.js + OpenStreetMap tiles.

  2) Open with a simple static server for best results:
       - Python 3:   python -m http.server 8000
       - Node:       npx http-server -p 8000

  3) Starts in MOCK mode (animated bus along sample route).
     Click "Toggle MOCK" to switch to LIVE mode (SSE/WebSocket hooks included).

  4) To connect a real backend stream:
     - Option A (SSE): set REALTIME_SOURCE.type = 'sse' and provide URL.
     - Option B (WebSocket): set REALTIME_SOURCE.type = 'ws' and provide URL.
     Payload expected:
       {"busId":"MM-01","lat":16.8661,"lng":96.1951,
        "speedKmh":38,"heading":90,"timestamp":<epoch_ms>,
        "occupancy":42}

  5) Edit ROUTE_POINTS and STOPS below to match your line.
  
required
pip install flask flask-socketio
  ==============================================================