import argparse
import os

os.environ["UNSLOTH_SKIP_TORCHVISION_CHECK"] = "1"

from unsloth import FastLanguageModel


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ckpt", required=True)
    parser.add_argument("--export-dir", required=True)
    args = parser.parse_args()

    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=args.ckpt,
        max_seq_length=1536,
        load_in_4bit=True,
    )
    model.save_pretrained_gguf(args.export_dir, tokenizer, quantization_method="q4_k_m")
    print(f"Exported GGUF to {args.export_dir}")


if __name__ == "__main__":
    main()
