import pathlib
import tempfile
import unittest
from PIL import Image
from runtime.drama.evaluation import image_measure, video_measure, write_evaluation,evidence_names,private_archive_names,group_result


class EvaluationEvidenceTests(unittest.TestCase):
    def test_duplicate_actor_cannot_receive_full_image_score(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = pathlib.Path(temp); Image.new('RGB',(64,64)).save(folder/'test.png')
            row = {'image':'test.png','faceCheck':{'actors':[{'cosine':1.0}], 'expectedFaces':1, 'detectedFaces':2}}
            self.assertEqual(image_measure(row,folder)['score'],70)

    def test_representative_frames_cannot_receive_full_video_score(self):
        self.assertIsNone(video_measure({'samples':[{'status':'matched'}]*3},pathlib.Path('.')))

    def test_midclip_identity_drift_reduces_score(self):
        good = {'status':'matched','actors':[{'cosine':.9}], 'expectedFaces':1, 'detectedFaces':1}
        bad = {**good,'status':'review','actors':[{'cosine':.5}]}
        row = {'sequenceCheck':{'frames':[good,bad,good],'scannedFrames':3,'minimumCosine':.5,'reviewFrames':[1]}, 'metadata':{'frames':121,'fps':24}}
        measured=video_measure(row,pathlib.Path('.'))
        self.assertEqual(measured['reviewFrames'],[1])
        self.assertLess(measured['score'],90)

    def test_manifest_does_not_hash_its_previous_self_or_include_tasks(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=pathlib.Path(temp)
            (folder/'voice-task-secret.json').write_text('{"private":true}')
            project={'id':'sample','title':'test','actors':[],'scenes':[]}
            write_evaluation(project,folder)
            _, manifest=write_evaluation(project,folder)
            names=[f['name'] for f in manifest['files']]
            self.assertEqual(names,['evaluation-report.json'])

    def test_previous_media_is_archived_without_becoming_public(self):
        with tempfile.TemporaryDirectory()as temp:
            folder=pathlib.Path(temp);(folder/'previous-voice.wav').write_bytes(b'original output')
            project={'actors':[],'scenes':[]}
            self.assertIn('previous-voice.wav',private_archive_names(project,folder))
            self.assertNotIn('previous-voice.wav',evidence_names(project,folder))

    def test_saved_fallback_cannot_clone_speech_into_a_stale_cast(self):
        from runtime.drama.benchmark import complete_fallback
        project={'castVersion':2,'scenes':[{'id':'s2','image':'current.png'}],
                 'evaluationAlternatives':[{'scenes':[{'id':'s2','castVersion':1,'image':'old.png','video':'old.mp4','dubbedVideo':'old-dub.mp4'}]}]}
        with self.assertRaisesRegex(ValueError,'참조'):
            complete_fallback(project,pathlib.Path('.'),None,lambda *args:None,lambda *args:None)

    def test_high_average_keeps_a_manual_extra_person_review_visible(self):
        rows=[{'status':'generated','measurement':{'score':99,'reviewRequired':False},'manualReview':{'status':'review'}}]
        group=group_result('anyid','anyid',rows,True)
        self.assertEqual(99,group['score'])
        self.assertEqual(1,group['reviewCases'])

if __name__=='__main__': unittest.main()
