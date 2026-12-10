"""Prévisualise les polygones VehiDE et convertit les régions en boîtes YOLO."""
import argparse
import json
import random
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps


def read_annotations(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def box(region, width, height):
    x, y = region["all_x"], region["all_y"]
    left, right = max(0, min(x)), min(width, max(x))
    top, bottom = max(0, min(y)), min(height, max(y))
    if right <= left or bottom <= top:
        return None
    return ((left + right) / (2 * width), (top + bottom) / (2 * height),
            (right - left) / width, (bottom - top) / height)


def preview(path, annotation, output):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    draw = ImageDraw.Draw(image)
    for region in annotation["regions"]:
        points = list(zip(region["all_x"], region["all_y"], strict=True))
        draw.line(points + [points[0]], fill="#ffd400", width=5)
        draw.text(points[0], region["class"], fill="#ffffff", stroke_width=2, stroke_fill="#101010")
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)


def export_split(split, names, annotations, photos, output, classes):
    images = output / "images" / split
    labels = output / "labels" / split
    images.mkdir(parents=True)
    labels.mkdir(parents=True)
    for name in names:
        path = photos[name]
        with Image.open(path) as image:
            width, height = ImageOps.exif_transpose(image).size
        lines = []
        for region in annotations[name]["regions"]:
            coordinates = box(region, width, height)
            if coordinates:
                lines.append(f"{classes[region['class']]} " + " ".join(f"{value:.8f}" for value in coordinates))
        shutil.copy2(path, images / name)
        (labels / f"{path.stem}.txt").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path("data/vehide"))
    parser.add_argument("--out", type=Path, default=Path("data/raw/yolo-vehide"))
    parser.add_argument("--preview", type=Path)
    parser.add_argument("--limit", type=int, help="Nombre maximal de photos d'entraînement à échantillonner")
    args = parser.parse_args()
    train = read_annotations(args.source / "0Train_via_annos.json")
    val = read_annotations(args.source / "0Val_via_annos.json")
    photos = {path.name: path for path in (args.source / "image").rglob("*") if path.is_file()}
    train_names = sorted(train.keys() & photos.keys())
    val_names = sorted((val.keys() & photos.keys()) - train.keys())
    if not train_names:
        parser.error("Aucune photo annotée d'entraînement disponible")
    print(f"Photos disponibles : entraînement {len(train_names)}/{len(train)}, validation {len(val_names)}/{len(val)}")
    if args.preview:
        name = next(name for name in train_names if train[name]["regions"])
        preview(photos[name], train[name], args.preview)
        print(f"Photo annotée : {args.preview}")
        return
    if args.out.exists():
        parser.error("Choisir un nouveau dossier de sortie pour éviter les étiquettes périmées")
    if args.limit is not None and args.limit < 2:
        parser.error("--limit doit être supérieur ou égal à 2")
    random.Random(42).shuffle(train_names)
    if args.limit is not None:
        train_names = train_names[:args.limit]
    if len(val_names) != len(val):
        if len(train_names) < 2:
            parser.error("Il faut au moins deux photos pour la séparation locale")
        size = max(1, len(train_names) // 5)
        val_names, train_names = train_names[:size], train_names[size:]
        val = train
        origin = "split local 80/20, graine 42"
    else:
        origin = "validation VehiDE fournie"
    classes = {name: index for index, name in enumerate(sorted(
        {region["class"] for annotation in train.values() for region in annotation["regions"]}))}
    export_split("train", train_names, train, photos, args.out, classes)
    export_split("val", val_names, val, photos, args.out, classes)
    lines = [f"path: {json.dumps(args.out.resolve().as_posix())}", "train: images/train", "val: images/val", "names:"]
    lines.extend(f"  {index}: {json.dumps(name)}" for name, index in classes.items())
    (args.out / "dataset.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(train_names)} train / {len(val_names)} val ({origin}). Classes : {', '.join(classes)}")


if __name__ == "__main__":
    main()
