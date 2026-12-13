import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from runtime.drama import gpu_lease
class GpuLeaseTests(unittest.TestCase):
 def test_memory_query_ignores_small_contexts_and_the_current_process(self):
  rows=f'{os.getpid()}, 32000\n123, 17316\n456, 300\n'
  with patch.object(gpu_lease.subprocess,'check_output',return_value=rows):self.assertEqual([123],gpu_lease.active_gpu_pids())
 def test_legacy_job_is_waited_for_and_a_second_client_cannot_overlap(self):
  import fcntl
  with tempfile.TemporaryDirectory()as d,patch.object(gpu_lease,'LOCK',Path(d)/'gpu.lock'),patch.object(gpu_lease,'active_gpu_pids',side_effect=[[123],[]]),patch.object(gpu_lease.time,'sleep')as sleep:
   lease=gpu_lease.acquire()
   try:
    sleep.assert_called_once_with(2)
    with (Path(d)/'gpu.lock').open('a')as other:
     with self.assertRaises(BlockingIOError):fcntl.flock(other,fcntl.LOCK_EX|fcntl.LOCK_NB)
   finally:lease.close()
