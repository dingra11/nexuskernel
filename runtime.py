"""Local workload supervisor; namespace/cgroup backend is explicitly opt-in."""
import os, sys, shutil, signal, subprocess, threading, time, uuid
from pathlib import Path
from dataclasses import dataclass, asdict, field

TASKS={'compute':"import time; print('compute ready',flush=True); time.sleep(0.3); print(sum(i*i for i in range(50000)),flush=True)", 'service':"import time; print('service ready',flush=True); time.sleep(30)", 'fail':"raise SystemExit(2)"}
@dataclass
class Job:
    id:str; task:str; cpu:int; memory:int; restarts:int; status:str='queued'; attempts:int=0; exit_code:int|None=None; logs:list=field(default_factory=list); created:float=field(default_factory=time.time)

class Scheduler:
    def __init__(self,slots=2,memory=512,mode='process',cgroup_root=None):
        self.slots=slots;self.memory=memory;self.mode=mode;self.cgroup_root=Path(cgroup_root) if cgroup_root else None
        if mode not in ('process','linux'): raise ValueError('invalid runtime')
        if mode=='linux' and (sys.platform!='linux' or not shutil.which('unshare') or not self.cgroup_root): raise RuntimeError('Linux unshare and delegated cgroup root required')
        self.jobs={};self.procs={};self.lock=threading.RLock();self.stopped=False
        self.loop=threading.Thread(target=self._loop,daemon=True);self.loop.start()
    def submit(self,task,cpu=1,memory=128,restarts=1):
        if task not in TASKS or not 1<=cpu<=self.slots or not 32<=memory<=self.memory or not 0<=restarts<=3: raise ValueError('invalid workload or resources')
        with self.lock:
            if self.stopped or len(self.jobs)>=100: raise ValueError('queue unavailable or full')
            j=Job(uuid.uuid4().hex[:12],task,cpu,memory,restarts);self.jobs[j.id]=j;return asdict(j)
    def snapshot(self):
        with self.lock:return {'mode':self.mode,'capacity':{'cpu':self.slots,'memory':self.memory},'jobs':[asdict(j) for j in self.jobs.values()]}
    def _loop(self):
        while not self.stopped:
            with self.lock:
                running=[j for j in self.jobs.values() if j.status=='running'];cpu=sum(j.cpu for j in running);mem=sum(j.memory for j in running)
                for j in self.jobs.values():
                    if j.status=='queued' and cpu+j.cpu<=self.slots and mem+j.memory<=self.memory:
                        j.status='running';j.attempts+=1;cpu+=j.cpu;mem+=j.memory
                        threading.Thread(target=self._execute,args=(j,),daemon=True).start()
            time.sleep(.05)
    def _execute(self,j):
        cg=None; p=None; code=-1; lines=[]
        try:
            cmd=[sys.executable,'-u','-c',TASKS[j.task]]
            if self.mode=='linux':
                cg=self.cgroup_root/j.id;cg.mkdir(exist_ok=False)
                (cg/'memory.max').write_text(str(j.memory*1024*1024));(cg/'cpu.max').write_text(f'{j.cpu*100000} 100000');(cg/'pids.max').write_text('64')
                # wrapper moves itself before exec; no shell or user-provided commands
                wrapper='import os,sys; open(sys.argv[1],"w").write(str(os.getpid())); os.execvp(sys.argv[2],sys.argv[2:])'
                cmd=[sys.executable,'-c',wrapper,str(cg/'cgroup.procs'),'unshare','--user','--map-root-user','--mount','--pid','--fork','--mount-proc','--net','--uts','--',*cmd]
            with self.lock:
                if j.status=='cancelled': return
                p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True,env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'PYTHONUNBUFFERED':'1'});self.procs[j.id]=p
            try: out,_=p.communicate(timeout=40)
            except subprocess.TimeoutExpired:
                self._kill(p);out,_=p.communicate()
            code=p.returncode;lines=out.splitlines()[-30:]
        except Exception as exc:lines=[str(exc)]
        finally:
            if cg:
                try:cg.rmdir()
                except OSError: pass
            with self.lock:
                self.procs.pop(j.id,None);j.logs.extend(lines);j.logs=j.logs[-50:];j.exit_code=code
                if j.status!='cancelled':j.status='succeeded' if code==0 else ('queued' if j.attempts<=j.restarts and not self.stopped else 'failed')
    @staticmethod
    def _kill(p):
        try:os.killpg(p.pid,signal.SIGKILL)
        except ProcessLookupError:pass
    def cancel(self,jid):
        with self.lock:
            j=self.jobs[jid]
            if j.status in ('queued','running'):
                j.status='cancelled';p=self.procs.get(jid)
                if p:self._kill(p)
            return asdict(j)
    def close(self):
        with self.lock:
            self.stopped=True
            for j in self.jobs.values():
                if j.status in ('queued','running'):self.cancel(j.id)
        self.loop.join(timeout=1)
