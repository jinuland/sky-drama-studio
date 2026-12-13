import unittest
from runtime.drama.shot_state import continuity_prompt
from runtime.drama.prompting import image_prompt,video_prompt
from runtime.drama.direction import direction_fingerprint
class ShotStateTests(unittest.TestCase):
 def scene(self):return {'id':'s1','visualPrompt':'A conversation.','motionPrompt':'She asks a question.','imageContinuity':'U1 is folded and supported by the man\'s right hand at the edge. Her hands are empty.','motionContinuity':'The same man retains U1 through the end. No handoff.'}
 def test_image_receives_start_state_without_future_actions(self):
  p=image_prompt(self.scene(),[])['prompt'];self.assertIn('Her hands are empty.',p);self.assertNotIn('No handoff.',p)
 def test_every_video_route_receives_start_and_end_state(self):
  for route in ['video','kandinsky6','minimax_h3','fasth3']:
   p=video_prompt(self.scene(),route)['prompt'];self.assertIn('Her hands are empty.',p,route);self.assertIn('No handoff.',p,route)
 def test_world_notes_never_request_offscreen_actor_in_empty_insert(self):
  s={'actorIds':[],'visualPrompt':'Empty train platform.','continuityNote':'Jiwoo holds an umbrella beside Seoyeon.'};self.assertEqual('',continuity_prompt(s,'video'));p=image_prompt(s,[])['prompt'];self.assertNotIn('Jiwoo',p);self.assertNotIn('Seoyeon',p)
 def test_saved_proposal_becomes_stale_when_shot_state_changes(self):
  s=self.scene();p={'castVersion':1};before=direction_fingerprint(p,s);s['imageContinuity']='Changed hand.';self.assertNotEqual(before,direction_fingerprint(p,s))
