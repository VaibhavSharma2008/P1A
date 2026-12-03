from dataclasses import dataclass, field
@dataclass
class DataQualityReport:
    source: str
    total_rows: int
    valid_rows: int
    rejected_rows: int = 0
    fatal_errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    timestamp_convention: str = "ISO 8601 with explicit +05:30 (IST), second precision"
    fee_formula_check: str = "net_pnl_inr = gross_pnl_inr - fees_inr"
    feature_contract_version: str = "P1A-O01-v1"
    def to_dict(self):
        return {"source":self.source,"total_rows":self.total_rows,"valid_rows":self.valid_rows,
                "rejected_rows":self.rejected_rows,"fatal_error_count":len(self.fatal_errors),
                "fatal_errors":self.fatal_errors,"warning_count":len(self.warnings),
                "warnings":self.warnings,"timestamp_convention":self.timestamp_convention,
                "fee_formula_check":self.fee_formula_check,"feature_contract_version":self.feature_contract_version}
