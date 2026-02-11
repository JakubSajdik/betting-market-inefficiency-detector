from __future__ import annotations


class PipelineError(RuntimeError):
    pass


class ExtractorError(PipelineError):
    """
    Raised when a bookmaker extractor adapter fails.
    """

    def __init__(self, *, book: str, stage: str, message: str) -> None:
        super().__init__(f"book={book} stage={stage} {message}")
        self.book = book
        self.stage = stage
        self.message = message

