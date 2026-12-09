import logging
import os
import tempfile

logger = logging.getLogger(__name__)

DEFAULT_VOICE = "Adam"
Vieneu_PRECISION = "fp32"

CLONE_REFERENCE_AUDIO_PATH: str | None = None

_vieneu_instance = None
_vieneu_load_failed = False

def _get_vieneu():
    """Lazy-load VieNeu v3 Turbo một lần và ÉP chạy CPU/ONNX."""
    global _vieneu_instance, _vieneu_load_failed

    if _vieneu_instance is not None:
        return _vieneu_instance

    if _vieneu_load_failed:
        return None

    try:
        from vieneu import Vieneu

        # Quan trọng: backend="onnx" để không tự chuyển sang GPU
        # nếu môi trường ZERO vô tình có torch/CUDA.
        _vieneu_instance = Vieneu(
            backend="onnx",
            precision=Vieneu_PRECISION,
        )

        logger.info(
            "VieNeu-TTS v3 Turbo đã load: backend=ONNX/CPU, precision=%s",
            Vieneu_PRECISION,
        )
        return _vieneu_instance

    except Exception as e:
        logger.exception("Không load được VieNeu-TTS CPU/ONNX: %s", e)
        _vieneu_load_failed = True
        return None

def generate_vieneu_audio_to_path(
    text: str,
    voice: str = DEFAULT_VOICE
) -> str | None:
    """
    Sinh audio bằng VieNeu-TTS v3 Turbo CPU/ONNX,
    lưu thành WAV tạm và trả về đường dẫn.
    """

    vieneu = _get_vieneu()
    if vieneu is None:
        return None

    try:
        if (
            CLONE_REFERENCE_AUDIO_PATH
            and os.path.isfile(CLONE_REFERENCE_AUDIO_PATH)
        ):
            audio = vieneu.infer(
                text,
                ref_audio=CLONE_REFERENCE_AUDIO_PATH,
            )
        else:
            audio = vieneu.infer(
                text,
                voice=voice,
            )

        with tempfile.NamedTemporaryFile(
            suffix=".wav",
            delete=False
        ) as tmp:
            tmp_path = tmp.name

        vieneu.save(audio, tmp_path)

        logger.info("VieNeu tạo audio thành công: %s", tmp_path)
        return tmp_path

    except Exception as e:
        logger.exception(
            "VieNeu-TTS CPU/ONNX sinh audio thất bại: %s",
            e,
        )
        return None
