# What this uses, and its licences

| What | Used for | Licence |
|---|---|---|
| [Qwen3.5-2B](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF) and [Qwen3.5-4B](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF), 4-bit, by the Qwen team | writing answers | Apache 2.0 |
| [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) by BAAI | turning messages into vectors | MIT |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) b13602 | running the models | MIT |
| [Bitext customer support dataset](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset) | some of the training and test questions | CDLA-Sharing-1.0 |
| [ABCD](https://github.com/asappresearch/abcd) by ASAPP | real customers' sentences among the questions, some shortened | MIT |
| [deepset/prompt-injections](https://huggingface.co/datasets/deepset/prompt-injections) | training the trick detector | Apache 2.0 |

The questions taken from Bitext (`source: bitext` in `questions/questions.jsonl`) stay under CDLA-Sharing-1.0.
The shop, its policies, customers and orders are made up.
