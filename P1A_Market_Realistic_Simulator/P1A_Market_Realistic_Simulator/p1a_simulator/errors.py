class DataValidationError(ValueError):
    def __init__(self, errors, total_errors=None):
        self.errors = list(errors)
        self.total_errors = total_errors if total_errors is not None else len(self.errors)
        preview = "\\n".join(f"  - {e}" for e in self.errors[:10])
        super().__init__(f"Input rejected in strict mode: {self.total_errors} fatal error(s).\\n{preview}")
