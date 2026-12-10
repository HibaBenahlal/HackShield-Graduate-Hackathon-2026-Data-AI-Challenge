"""Affine YOLOv8 sur le split produit par vision.prepare."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--model", default="yolov8n.pt")
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    from ultralytics import YOLO
    model = YOLO(args.model)
    model.train(data=str(args.data.resolve()), epochs=args.epochs, device=args.device,
                seed=42, project="runs/vehide")
    metrics = model.val(data=str(args.data.resolve()), device=args.device)
    print(f"mAP@50 : {metrics.box.map50:.4f}")


if __name__ == "__main__":
    main()
