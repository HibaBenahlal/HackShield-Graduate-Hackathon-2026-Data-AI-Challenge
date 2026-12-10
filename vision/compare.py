"""Compare les deux détecteurs sur exactement les mêmes images."""
import argparse
import json
from pathlib import Path

PROMPTS = {
    "be_den": "broken vehicle light",
    "mat_bo_phan": "missing vehicle part",
    "mop_lom": "dented car body",
    "rach": "torn vehicle body panel",
    "thung": "hole in car body",
    "tray_son": "scratched car paint",
    "vo_kinh": "broken vehicle glass",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--trained", type=Path, required=True)
    parser.add_argument("--world", default="yolov8s-worldv2.pt")
    parser.add_argument("--out", type=Path, default=Path("results/vision-comparison.json"))
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    from ultralytics import YOLO, YOLOWorld
    from ultralytics.data.utils import check_det_dataset

    data = str(args.data.resolve())
    names = check_det_dataset(data)["names"]
    world = YOLOWorld(args.world)
    world.set_classes([PROMPTS[names[index]] for index in range(len(names))])
    # Les identifiants prédits par les invites suivent l'ordre des classes VehiDE.
    world.model.names = dict(names)
    scores = {}
    for name, model in (("yolov8", YOLO(str(args.trained))), ("yolo_world", world)):
        metric = model.val(data=data, device=args.device, imgsz=640, workers=0, batch=4,
                           plots=False, project="runs/vision-comparison", name=name)
        scores[name] = {"map50": float(metric.box.map50), "map50_95": float(metric.box.map)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(scores, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
