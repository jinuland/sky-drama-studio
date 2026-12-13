import importlib,tempfile,unittest
from unittest.mock import patch
from runtime.drama.store import Store
class ProductionTests(unittest.TestCase):
 def test_auto_draft_keeps_parent_running_through_all_phases_and_requires_review(self):
  api=importlib.import_module('runtime.drama.app')
  with tempfile.TemporaryDirectory()as d:
   s=Store(d);p=s.create('owner','연구실에서 지민이 대답하는 충분히 긴 이야기입니다.','휴먼 드라마')
   p.update(actors=[{'id':'a','name':'지민','kind':'human'}],scenes=[{'id':'s1','actorIds':['a'],'dialogue':'지민: 여기 있어.','duration':5}]);s.put(p)
   key=s.enqueue(p['id'],'produce',options={});job=s.next();calls=[]
   def step(child):
    self.assertTrue(child['nested']);self.assertEqual('running',s.jobs(p['id'])[0]['state']);calls.append(child['kind']);current=s.get(p['id'])
    if child['kind']=='cast':current['actors'][0]['portrait']='a.png'
    elif child['kind']=='voices':current['actors'][0]['voiceReference']='a.wav'
    elif child['kind']=='storyboard':current['scenes'][0]['image']='frame.png';current['castLocked']=True
    elif child['kind']=='video':current['scenes'][0].update(video='raw.mp4',dubbedVideo='final.mp4')
    elif child['kind']=='export':self.assertTrue(child['options']['automaticDraft']);current['export']={'video':'movie.mp4'}
    s.put(current)
   original=api.run_job
   with patch.object(api,'store',s),patch.object(api,'run_job',side_effect=step),patch.object(api,'fast_h3_status',return_value={'ready':True}),patch.object(api,'backup'):
    original(job)
   self.assertEqual(['cast','voices','storyboard','video','export'],calls)
   self.assertEqual('done',s.jobs(p['id'])[0]['state']);self.assertTrue(s.get(p['id'])['export']['isDraft']);self.assertEqual('review_ready',s.get(p['id'])['status']);s.db.close()
