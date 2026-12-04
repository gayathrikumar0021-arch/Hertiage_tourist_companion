from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from backend.travel import weather
from starlette.concurrency import run_in_threadpool
import asyncio
app=FastAPI(title='Heritage Companion API')
@app.get('/health')
def health(): return {'status':'ok'}
@app.get('/weather')
def forecast(lat:float,lon:float): return weather(lat,lon)
@app.websocket('/ws/weather')
async def updates(ws:WebSocket):
    await ws.accept()
    try:
        lat=float(ws.query_params['lat']); lon=float(ws.query_params['lon'])
        while True:
            try: await ws.send_json({'weather':await run_in_threadpool(weather,lat,lon),'crowd':{'status':'simulation only','level':'moderate'}})
            except Exception: await ws.send_json({'error':'Weather unavailable'})
            await asyncio.sleep(300)
    except WebSocketDisconnect: pass
    except (ValueError,KeyError): await ws.close(code=1008)
