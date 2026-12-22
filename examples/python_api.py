"""Run reelscribe from Python.

    python examples/python_api.py ./recording.mp4
"""

import sys

from reelscribe import Pipeline, Settings


def main(source: str) -> None:
    pipe = Pipeline(Settings.load(), progress=print)
    result = pipe.run(
        source,
        transcriber="openai",
        llms=["anthropic"],
        templates=["meeting-notes", "examples/templates/bug-bash.md"],
        outputs=["transcript", "srt", "review", "template-review"],
    )
    print(f"\nTranscript: {len(result.transcript.text.split())} words")
    for review in result.reviews:
        print(f"{review.kind:<9} {review.template or '-':<14} {review.provider}:{review.model} -> {review.path}")
    if result.errors:
        print("Errors:", result.errors)


if __name__ == "__main__":
    main(sys.argv[1])
