"""Conservative photo-scene classification, fully local with cached OpenCLIP weights."""
from __future__ import annotations
import math
import os
from pathlib import Path
from PIL import Image, ImageOps
from crop_core import Skip

PROMPTS = {
    "flight": (
        "a photograph of an airplane flying in the sky during an airshow",
        "a photograph of airborne aircraft performing aerobatics above the ground",
        "a telephoto photograph of an airplane in flight, seen from the ground",
        "an airshow formation of aircraft flying through the sky",
    ),
    "indoor": (
        "a photograph inside an aircraft museum or indoor aviation exhibition",
        "a parked airplane inside an enclosed hangar under a roof",
        "a photograph of an indoor airplane display surrounded by walls and ceiling",
        "a photograph inside an exhibition building with aviation exhibits",
    ),
    "ground": (
        "a photograph of a stationary aircraft parked on a runway or airport apron",
        "a static aircraft display outdoors with ground, spectators and signs",
        "a photograph of an airplane on the ground with its wheels on pavement",
        "a photograph of an aircraft parked in front of a hangar",
    ),
    "other": (
        "a photograph of a crowd of visitors at an aviation event",
        "a photograph of a detailed aircraft cockpit, engine or mechanical part",
        "a photograph of an empty sky, landscape, buildings or unrelated subject",
        "a photograph of an ambiguous aviation scene without a clearly flying plane",
    ),
}
MODEL = "ViT-B-32-quickgelu"
WEIGHTS = "scene_vit_b32_openai.pt"

def decide_scene(scores, minimum=.65, gap=.15):
    """Scores are relative model similarities, not calibrated probabilities."""
    if set(scores) != set(PROMPTS) or any(not math.isfinite(float(v)) or v < 0 for v in scores.values()):
        return "unknown"
    ranked = sorted(scores.items(), key=lambda item:item[1], reverse=True)
    (label, best), (_, second) = ranked[:2]
    if best < minimum or best <= second or best-second + 1e-12 < gap or label == "other":
        return "unknown"
    return label

def setup_scene(models: Path):
    import torch
    import open_clip
    models.mkdir(exist_ok=True)
    weights = models / WEIGHTS
    if not weights.is_file():
        model, _, _ = open_clip.create_model_and_transforms(
            MODEL, pretrained="openai", device="cpu", cache_dir=str(models/"clip_cache"))
        tmp = weights.with_suffix(".tmp")
        torch.save(model.state_dict(), tmp)
        os.replace(tmp, weights)
    clf = SceneClassifier(models, "cpu")
    print("Scene model loaded:", clf.classify(Image.new("RGB",(800,600)))[0])

class SceneClassifier:
    def __init__(self, models: Path, device):
        path = models / WEIGHTS
        if not path.is_file():
            raise RuntimeError("Scene weights missing. Run install_scene_model.bat, or choose all aircraft.")
        import torch
        import open_clip
        self.torch = torch
        self.device = "cuda:0" if device != "cpu" and torch.cuda.is_available() else "cpu"
        if device == "gpu" and self.device == "cpu":
            raise RuntimeError("CUDA unavailable")
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(
            MODEL, pretrained=str(path), device=self.device)
        self.model.eval()
        tokenizer = open_clip.get_tokenizer(MODEL)
        with torch.inference_mode():
            embs = []
            for phrases in PROMPTS.values():
                v = self.model.encode_text(tokenizer(list(phrases)).to(self.device)).float()
                v = torch.nn.functional.normalize(v, dim=-1).mean(dim=0)
                embs.append(torch.nn.functional.normalize(v, dim=0))
            self.text = torch.stack(embs)

    def classify(self, image):
        # Preserve the whole original scene rather than discarding edges with a center crop.
        padded = ImageOps.pad(image, (224,224), method=Image.Resampling.BICUBIC,
                              color=(127,127,127), centering=(.5,.5))
        with self.torch.inference_mode():
            t = self.preprocess(padded).unsqueeze(0).to(self.device)
            feature = self.torch.nn.functional.normalize(self.model.encode_image(t).float(), dim=-1)
            scores = (100.0 * feature @ self.text.T).softmax(dim=-1)[0].cpu().tolist()
        result = dict(zip(PROMPTS,scores))
        return decide_scene(result), result

class FlightOnlyDetector:
    """Wrap the existing YOLO box detector, classify before crop coordinates are produced."""
    def __init__(self, detector, classifier, minimum=.65, gap=.15):
        self.detector=detector
        self.classifier=classifier
        self.description=detector.description
        self.last_scene=""
        if not .25 <= minimum <= 1 or not 0 <= gap <= 1:
            raise ValueError("Invalid scene thresholds")
        self.minimum, self.gap = minimum, gap
    def detect(self,path,cancel):
        from detector import embedded_preview
        if cancel(): raise InterruptedError()
        image=embedded_preview(path)
        _,scores=self.classifier.classify(image)
        label=decide_scene(scores,self.minimum,self.gap)
        lead=scores["flight"]-max(scores[k] for k in PROMPTS if k!="flight")
        self.last_scene = ("scene=" + label + " " + ", ".join(f"{k}={v:.3f}" for k,v in scores.items())
                           + f"; flight lead={lead:.3f}; minimum={self.minimum:.3f}; required gap={self.gap:.3f}")
        if label!="flight":
            raise Skip("Flight-only filter: "+self.last_scene)
        if cancel(): raise InterruptedError()
        result = self.detector.detect_image(image,cancel)
        self.last_preview = image.info.get("airshow_preview_source","embedded preview")
        return result
