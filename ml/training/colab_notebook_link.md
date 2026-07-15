# YOLO Training

Training runs on Google Colab (T4 GPU, free tier), not locally — dataset and training are too heavy for a laptop-scale hackathon workflow.

## Flow
1. Dataset lives in Google Drive as `dataset.zip` (`images/{train,val}`, `labels/{train,val}`, YOLO format).
2. Colab mounts Drive, unzips locally, remaps labels to the merged 16-class taxonomy (`ml/dataset_scripts/merge_classes.py` — mirror of the Colab cell).
3. Training checkpoints save directly to Drive (`project=` path), not Colab's local disk, so a runtime disconnect doesn't lose progress.
4. Final `best.pt` gets copied into `backend/app/cv/weights/` for inference — this file is gitignored (too large / changes often), so pull it manually or via a fetch script before running the backend locally.

## Class taxonomy
See `docs/PROJECT.md` Appendix A for the full 16-class merged mapping and confidence notes per class.

## Current status
- [ ] Baseline YOLOv8n run (32-class, unmerged) — mAP50 0.302
- [ ] Merged 16-class taxonomy applied
- [ ] YOLOv8s retrain at imgsz=960
- [ ] Final weights validated and copied to `backend/app/cv/weights/`
