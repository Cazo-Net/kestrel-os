# Work by others in the Valcon AI assistant

**Model: Huihui-Qwen3-4B-abliterated-v2**, by huihui-ai, a changed version of Qwen3-4B by the Qwen team at
Alibaba Cloud. Apache License 2.0, in `/usr/share/common-licenses/Apache-2.0` on this system.
Valcon ships huihui-ai's own Q4_K_M file, unchanged. "Abliterated" means that the author removed most of the
model's trained refusals. The author advises using it for research, testing or controlled environments, and
against using it directly in production or public-facing commercial applications.

- https://huggingface.co/huihui-ai/Huihui-Qwen3-4B-abliterated-v2
- https://huggingface.co/Qwen/Qwen3-4B

**Optional smaller model: Qwen3.5-2B**, by the Qwen team at Alibaba Cloud. Apache License 2.0. It is not in the
image. `valcon-ai model get light` downloads Ollama's Q4_K_M file, unchanged.

- https://huggingface.co/Qwen/Qwen3.5-2B
- https://ollama.com/library/qwen3.5

**Optional larger model: Huihui-Qwen3-8B-abliterated-v2**, by huihui-ai, a changed version of Qwen3-8B by the Qwen
team at Alibaba Cloud. Apache License 2.0. It is not in the image. `valcon-ai model get large` downloads huihui-ai's
Q4_K_M file, unchanged. The same advice from its author applies as for the model above.

- https://huggingface.co/huihui-ai/Huihui-Qwen3-8B-abliterated-v2
- https://huggingface.co/Qwen/Qwen3-8B

**Chat template: `templates/qwen3.jinja`**, from Qwen/Qwen3-4B, unchanged. Apache License 2.0.

**Model server: llama.cpp**, by the ggml authors. MIT License. Built from Debian's source package; see
`/usr/share/doc/valcon-ai-runtime/copyright`.

**Window toolkit: Qt for Python (PySide6)**, from Debian's packages, used under the LGPL.
