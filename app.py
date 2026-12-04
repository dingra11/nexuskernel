import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from runtime import Scheduler

@asynccontextmanager
async def lifespan(app):
    app.state.scheduler=Scheduler(mode=os.getenv('RUNTIME_MODE','process'),cgroup_root=os.getenv('CGROUP_ROOT'))
    yield
    app.state.scheduler.close()
app=FastAPI(title='NexusKernel',lifespan=lifespan)
class Workload(BaseModel):
    task:str='compute'
    cpu:int=Field(1,ge=1,le=2)
    memory:int=Field(128,ge=32,le=512)
    restarts:int=Field(1,ge=0,le=3)
@app.get('/api/status')
def status():return app.state.scheduler.snapshot()
@app.post('/api/jobs',status_code=202)
def submit(w:Workload):
    try:return app.state.scheduler.submit(w.task,w.cpu,w.memory,w.restarts)
    except ValueError as e:raise HTTPException(400,str(e))
@app.post('/api/jobs/{jid}/cancel')
def cancel(jid:str):
    try:return app.state.scheduler.cancel(jid)
    except KeyError:raise HTTPException(404,'unknown workload')
app.mount('/',StaticFiles(directory=Path(__file__).parent/'web',html=True),name='web')
