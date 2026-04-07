class RedlineError(RuntimeError):
    pass


class SelectionError(RedlineError):
    pass


class NoChangesResult(RedlineError):
    def __init__(self, summary, model_used="openrouter/auto"):
        super().__init__(summary)
        self.model_used = model_used
