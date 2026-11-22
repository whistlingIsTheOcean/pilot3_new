import os
import sys
from functools import lru_cache
from pathlib import Path
from threading import RLock


MODEL_ROOT = Path(os.environ.get("PILOT_SEARCH_MODELS", Path(__file__).resolve().parents[2] / ".models"))
BART_ID = "facebook/bart-large-mnli"
ENCODER_ID = "BAAI/bge-small-en-v1.5"
LABELS = {
    "paper_search": "The user wants research papers about a specified topic.",
    "author_works": "The user wants a bibliography of work by a particular author.",
    "method_discovery": "The user wants to discover methods that solve a particular task.",
}
MODEL_LOCK = RLock()


class ModelUnavailable(RuntimeError):
    """An optional experiment could not load its local model."""


@lru_cache(maxsize=1)
def _spacy():
    try:
        import spacy

        return spacy.load("en_core_web_sm", exclude=["parser", "attribute_ruler", "lemmatizer"])
    except (ImportError, OSError, ValueError) as error:
        raise ModelUnavailable("spaCy 英文模型不可用，槽位抽取改用规则。") from error


def named_entities(text):
    with MODEL_LOCK:
        entities = _spacy()(text).ents
    return tuple((item.label_, item.start_char, item.end_char) for item in entities)


@lru_cache(maxsize=2)
def _transformer(kind):
    path = MODEL_ROOT / kind
    if not (path / "model.safetensors").is_file():
        raise ModelUnavailable(f"{kind} 模型权重未准备，运行 python -m pilot_search models {kind}。")
    try:
        import torch
        from transformers import AutoConfig, AutoModel, AutoModelForSequenceClassification, AutoTokenizer

        cls = AutoModelForSequenceClassification if kind == "bart" else AutoModel
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        if sys.platform == "win32":
            # The PyTorch mmap loader can fault on Windows. Load the same safetensors via file reads.
            from safetensors import safe_open

            config = AutoConfig.from_pretrained(path, local_files_only=True)
            with torch.device("meta"):
                model = cls.from_config(config)
            with safe_open(path / "model.safetensors", framework="pt", backend="pread") as checkpoint:
                state = {key: checkpoint.get_tensor(key) for key in checkpoint.keys()}
            missing, extra = model.load_state_dict(state, strict=False, assign=True)
            tied = (
                {"model.encoder.embed_tokens.weight", "model.decoder.embed_tokens.weight"}
                if kind == "bart" else set()
            )
            expected_extra = (
                {"model.encoder.version", "model.decoder.version"}
                if kind == "bart" else {"embeddings.position_ids"}
            )
            if set(missing) - tied or set(extra) - expected_extra:
                raise RuntimeError(f"unexpected checkpoint keys: missing={missing}, extra={extra}")
            model.tie_weights()
            if kind == "encoder":
                embeddings = model.embeddings
                embeddings.position_ids = torch.arange(config.max_position_embeddings).unsqueeze(0)
                embeddings.token_type_ids = torch.zeros_like(embeddings.position_ids)
            if any(item.is_meta for group in (model.parameters(), model.buffers()) for item in group):
                raise RuntimeError("checkpoint left tensors uninitialized")
        else:
            model = cls.from_pretrained(path, local_files_only=True)
        model.eval()
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        raise ModelUnavailable(f"{kind} 模型加载失败：{error}") from error
    return torch, tokenizer, model


def classify(text):
    with MODEL_LOCK:
        torch, tokenizer, model = _transformer("bart")
        encoded = tokenizer(
            [text] * len(LABELS), list(LABELS.values()), return_tensors="pt",
            padding=True, truncation="only_first", max_length=256,
        )
        entailment = next(value for key, value in model.config.label2id.items() if key.lower() == "entailment")
        with torch.inference_mode():
            scores = model(**encoded).logits[:, entailment].softmax(dim=0).tolist()
    return dict(zip(LABELS, scores))


def encode(texts):
    with MODEL_LOCK:
        torch, tokenizer, model = _transformer("encoder")
        encoded = tokenizer(list(texts), return_tensors="pt", padding=True, truncation=True, max_length=128)
        with torch.inference_mode():
            vectors = model(**encoded).last_hidden_state[:, 0]
            return torch.nn.functional.normalize(vectors, p=2, dim=1)


def download_models(kind):
    from huggingface_hub import snapshot_download

    choices = {"bart": BART_ID, "encoder": ENCODER_ID}
    for name, repo in choices.items():
        if kind in (name, "all"):
            snapshot_download(
                repo_id=repo,
                local_dir=MODEL_ROOT / name,
                allow_patterns=["*.json", "*.txt", "model.safetensors"],
            )
