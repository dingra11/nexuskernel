import time
import pytest
from runtime import Scheduler

def wait(s,jid,status):
    end=time.monotonic()+6
    while time.monotonic()<end:
        j=next(x for x in s.snapshot()['jobs'] if x['id']==jid)
        if j['status']==status:return j
        time.sleep(.05)
    raise AssertionError(j)

def test_compute_and_retry():
    s=Scheduler()
    try:
        a=s.submit('compute'); b=s.submit('fail',restarts=2)
        assert wait(s,a['id'],'succeeded')['exit_code']==0
        assert wait(s,b['id'],'failed')['attempts']==3
    finally:s.close()
def test_capacity_cancel():
    s=Scheduler(slots=1,memory=128)
    try:
        a=s.submit('service');wait(s,a['id'],'running');b=s.submit('compute');time.sleep(.15)
        assert next(j for j in s.snapshot()['jobs'] if j['id']==b['id'])['status']=='queued'
        s.cancel(a['id']);assert wait(s,b['id'],'succeeded')
        with pytest.raises(ValueError):s.submit('unknown')
    finally:s.close()
