"""FaceNet cosine checks are review aids, not an identity guarantee.

One-to-one assignment prevents one generated face from passing for both actors.
Absent/occluded faces remain unverified rather than receiving a fabricated score.
"""
import threading
import numpy as np
from scipy.optimize import linear_sum_assignment

def assign_faces(reference, observed, threshold=0.62):
    if not reference: return {'status': 'not_applicable', 'actors': [], 'method': 'FaceNet/VGGFace2 cosine', 'threshold': threshold}
    names = list(reference)
    results = {name: {'actorId': name, 'cosine': None, 'status': 'unverified'} for name in names}
    valid = [name for name in names if reference[name] is not None]
    if observed and valid:
        refs = np.stack([reference[n] for n in valid]); faces = np.stack(observed)
        refs = refs / np.linalg.norm(refs, axis=1, keepdims=True).clip(1e-9)
        faces = faces / np.linalg.norm(faces, axis=1, keepdims=True).clip(1e-9)
        scores = refs @ faces.T
        rows, cols = linear_sum_assignment(-scores)
        for row, col in zip(rows, cols):
            value = float(scores[row, col])
            results[valid[row]] = {'actorId': valid[row], 'cosine': round(value, 6), 'status': 'matched' if value >= threshold else 'review'}
    return {'status': 'matched' if all(v['status'] == 'matched' for v in results.values()) and len(observed) == len(reference) else 'review', 'actors': list(results.values()), 'detectedFaces': len(observed), 'expectedFaces': len(reference), 'method': 'FaceNet/VGGFace2 cosine', 'threshold': threshold, 'note': '실험용 얼굴 특징 유사도입니다. 배우 동일성을 보장하지 않습니다.'}

class FaceChecker:
    def __init__(self):
        self.detector = self.encoder = None
        self.lock = threading.RLock()

    def embeddings(self, image):
        with self.lock:
            return self._embeddings(image)

    def _embeddings(self, image):
        import torch
        if self.detector is None:
            from facenet_pytorch import MTCNN, InceptionResnetV1
            self.detector = MTCNN(keep_all=True, device='cpu', min_face_size=32)
            self.encoder = InceptionResnetV1(pretrained='vggface2').eval()
        # Bound CPU detector cost while preserving enough facial detail.
        image = image.copy(); image.thumbnail((1024, 1024))
        with torch.inference_mode():
            faces, probs = self.detector(image, return_prob=True)
            if faces is None: return []
            faces = faces[[i for i, p in enumerate(probs) if p is not None and p >= 0.96]]
            if not len(faces): return []
            return [v for v in self.encoder(faces).numpy()]

    def check(self, references, image):
        if not references:return assign_faces({},[])
        reference = {}
        for key, portrait in references.items():
            found = self.embeddings(portrait)
            reference[key] = found[0] if len(found) == 1 else None
        return assign_faces(reference, self.embeddings(image))

    def check_sequence(self, references, frames):
        """Inspect every decoded frame, computing reference embeddings once."""
        if not references:
            count=sum(1 for _ in frames)
            return {'status':'not_applicable','scannedFrames':count,'reviewFrames':[],'minimumCosine':None,'frames':[],'note':'사람 얼굴 참조가 없어 얼굴 검사를 적용하지 않았습니다. 프레임은 디코딩했으며 비인간 외형은 별도 시각 검토가 필요합니다.'}
        reference = {}
        for key, portrait in references.items():
            found = self.embeddings(portrait)
            reference[key] = found[0] if len(found) == 1 else None
        samples = []
        for index, frame in enumerate(frames):
            samples.append({'frame':index, **assign_faces(reference, self.embeddings(frame))})
        values = [a['cosine'] for s in samples for a in s['actors'] if a['cosine'] is not None]
        return {'status':'matched' if samples and all(s['status']=='matched' for s in samples) else 'review',
                'scannedFrames':len(samples), 'reviewFrames':[s['frame'] for s in samples if s['status']!='matched'],
                'minimumCosine':min(values) if values else None, 'frames':samples,
                'note':'디코딩한 모든 프레임에서 얼굴 수와 기준 배우 특징을 비교했습니다. 얼굴 특징 검사는 시각적 품질이나 동일성을 보장하지 않습니다.'}

    def check_video(self, references, path):
        import av
        with av.open(str(path)) as container:
            return self.check_sequence(references, (frame.to_image() for frame in container.decode(video=0)))
