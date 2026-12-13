"""Cooperative host-wide GPU lease shared by isolated inference subprocesses."""
import fcntl,os,pathlib,subprocess,time
LOCK=pathlib.Path('/tmp/scene-studio-gpu.lock')
def active_gpu_pids():
    try:
        rows=subprocess.check_output(['nvidia-smi','--query-compute-apps=pid,used_gpu_memory','--format=csv,noheader,nounits'],text=True,timeout=10)
    except (OSError,subprocess.SubprocessError):return []
    result=[]
    for row in rows.splitlines():
        try:pid,memory=(int(x.strip())for x in row.split(','))
        except ValueError:continue
        if pid!=os.getpid()and memory>768:result.append((pid,memory))
    # Allow small idle CUDA contexts; measured long H3 peak is ~32 GiB on a 44 GiB GPU.
    return [pid for pid,_ in result] if sum(memory for _,memory in result)>4096 else []

def acquire(wait_seconds=1200):
    lease=LOCK.open('a')
    print('Waiting for the shared GPU lease',flush=True)
    fcntl.flock(lease,fcntl.LOCK_EX)
    deadline=time.monotonic()+wait_seconds
    while active_gpu_pids():
        if time.monotonic()>deadline:
            lease.close();raise TimeoutError('Shared GPU remains occupied by a legacy inference process; existing work was not interrupted')
        time.sleep(2)
    print('Shared GPU lease acquired',flush=True)
    return lease
