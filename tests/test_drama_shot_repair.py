import copy
from unittest.mock import Mock,patch
from PIL import Image
from test_drama_image_candidates import ImageCandidateTests

class ShotRepairTests(ImageCandidateTests):
 def test_visual_review_checks_actual_video_start_even_when_keyframe_differs(self):
  import subprocess,io,json
  from runtime.drama.shot_repair import review
  folder=self.api.DATA/self.p['id'];Image.new('RGB',(64,64),'blue').save(folder/'old.png')
  subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=red:s=64x64:r=24:d=0.5','-f','lavfi','-i','color=c=blue:s=64x64:r=24:d=1.5','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','libx264',str(folder/'early-drift.mp4')],check=True,capture_output=True)
  scene=self.p['scenes'][0];scene.update(video='early-drift.mp4',editDuration=2)
  client=Mock();client.converse.return_value={'stopReason':'end_turn','output':{'message':{'content':[{'text':json.dumps({'status':'review','issues':[],'unknowns':[]})}]}}}
  with patch('boto3.client',return_value=client):result,files=review(self.p,scene,folder,lambda *a:None)
  self.assertIn('video start',[x['label']for x in result['evidence']]);self.assertIn('video early',[x['label']for x in result['evidence']])
  content=client.converse.call_args.kwargs['messages'][0]['content'];images=[Image.open(io.BytesIO(x['image']['source']['bytes'])).convert('RGB')for x in content if 'image'in x]
  self.assertGreater(images[0].getpixel((20,20))[2],200) # supplied still is blue
  self.assertTrue(any(im.getpixel((20,20))[0]>200 and im.getpixel((20,20))[2]<30 for im in images[1:])) # actual opening drift is red
 def test_edit_command_is_not_replayed_as_the_next_video_scene_description(self):
  from runtime.drama.prompting import video_prompt
  folder=self.api.DATA/self.p['id'];Image.new('RGB',(32,18),'red').save(folder/'old.png')
  instruction='REMOVE_THE_RED_PROP_SENTINEL from this image.';final='Chest-up reaction of the woman with a blurred shoulder at the edge.'
  r=self.client.post(self.base+'/scenes/s1/repair',json={'instruction':instruction,'resultingVisualPrompt':final,'motionPrompt':'She looks up and asks once.'});self.assertEqual(202,r.status_code,r.text)
  job=self.store.next();engine=Mock();engine.scene.return_value=Image.new('RGB',(32,18),'blue')
  with patch.object(self.api,'engine',engine),patch.object(self.api,'checked',return_value={'status':'review'}):self.api.run_job(job)
  c=self.store.get(self.p['id'])['scenes'][0]['imageCandidates'][0];self.assertIn(instruction,c['imageMeta']['promptAudit']['prompt']);self.assertEqual(final,c['sceneChanges']['visualPrompt'])
  r=self.client.post(self.base+'/scenes/s1/image-candidates/select',json={'candidateId':c['id']});self.assertEqual(200,r.status_code,r.text);shot=r.json()['scenes'][0];p=video_prompt(shot,'kandinsky6')['prompt'];self.assertIn(final,p);self.assertNotIn(instruction,p)
 def test_repair_is_a_current_image_edit_until_selected_and_old_take_can_be_restored(self):
  folder=self.api.DATA/self.p['id'];Image.new('RGB',(32,18),'red').save(folder/'old.png')
  before=copy.deepcopy(self.p['scenes'][0]);response=self.client.post(self.base+'/scenes/s1/repair',json={'instruction':'Remove only the duplicate umbrella; keep the man holding the original.','motionPrompt':'His right hand keeps the one umbrella still.'});self.assertEqual(202,response.status_code,response.text)
  engine=Mock();engine.scene.return_value=Image.new('RGB',(32,18),'blue');job=self.store.next()
  with patch.object(self.api,'engine',engine),patch.object(self.api,'checked',return_value={'status':'review'}):self.api.run_job(job)
  p=self.store.get(self.p['id']);shot=p['scenes'][0];self.assertEqual('old.png',shot['image']);self.assertEqual('old.mp4',shot['video']);self.assertEqual(before['motionPrompt'],shot['motionPrompt']);self.assertEqual((255,0,0),engine.scene.call_args.args[2][0].getpixel((0,0)))
  record=shot['imageCandidates'][0];self.assertEqual('old.png',record['baseImage']);self.assertEqual('edit_current_image',record['imageMeta']['source'])
  response=self.client.post(self.base+'/scenes/s1/image-candidates/select',json={'candidateId':record['id']});self.assertEqual(200,response.status_code,response.text);shot=response.json()['scenes'][0];self.assertEqual('His right hand keeps the one umbrella still.',shot['motionPrompt']);self.assertNotIn('video',shot);self.assertTrue(next(c for c in shot['imageCandidates']if c['id']==record['id'])['selectable'])
  response=self.client.post(self.base+'/scenes/s1/takes/restore',json={'takeId':shot['takeHistory'][0]['id']});self.assertEqual(200,response.status_code,response.text);restored=response.json()['scenes'][0];self.assertEqual('old.mp4',restored['video']);self.assertEqual(before['motionPrompt'],restored['motionPrompt']);self.assertEqual(2,len(restored['takeHistory']))
 def test_repair_cannot_apply_to_a_different_base_image(self):
  folder=self.api.DATA/self.p['id'];Image.new('RGB',(32,18),'red').save(folder/'old.png');self.client.post(self.base+'/scenes/s1/repair',json={'instruction':'Remove a duplicated prop.'});job=self.store.next();engine=Mock();engine.scene.return_value=Image.new('RGB',(32,18))
  with patch.object(self.api,'engine',engine),patch.object(self.api,'checked',return_value={'status':'review'}):self.api.run_job(job)
  p=self.store.get(self.p['id']);candidate=p['scenes'][0]['imageCandidates'][0];p['scenes'][0]['image']='other.png';self.store.put(p)
  response=self.client.post(self.base+'/scenes/s1/image-candidates/select',json={'candidateId':candidate['id']});self.assertEqual(409,response.status_code)
