import csv
import pytest
from p1a_simulator.errors import DataValidationError
from p1a_simulator.pipeline import load_and_engineer
from p1a_simulator.generator import generate_datasets
from p1a_simulator.constants import RAW_COLUMNS

def write(path,rows,header=RAW_COLUMNS):
    with open(path,"w",newline="",encoding="utf-8") as f:
        w=csv.writer(f); w.writerow(header); w.writerows(rows)
    return path

def test_valid_pipeline_and_output_columns(tmp_path):
    p=write(tmp_path/"x.csv",[["X","2026-10-05T10:05:00+05:30","2026-10-05T10:35:00+05:30","20000.00","160.00","20.00"]])
    table,report=load_and_engineer(p)
    assert table[0]["net_pnl_inr"]=="140.00"
    assert table[0]["net_return_pct"]=="0.7"
    assert table[0]["entry_minute_of_day"]=="605"
    assert report.valid_rows==1

def test_rejects_duplicate_and_bad_shape_entire_file(tmp_path):
    row=["X","2026-10-05T10:05:00+05:30","2026-10-05T10:35:00+05:30","20000.00","160.00","20.00"]
    p=write(tmp_path/"x.csv",[row,row])
    with pytest.raises(DataValidationError): load_and_engineer(p)

def test_generator_outputs_contract_and_is_loadable(tmp_path):
    result=generate_datasets(tmp_path/"raw",tmp_path/"manifest",seed=123,sessions=6,trades_per_session=(3,5))
    for path in [result["injected_path"],result["null_path"]]:
        with open(path,encoding="utf-8",newline="") as f:
            reader=csv.DictReader(f); assert tuple(reader.fieldnames)==RAW_COLUMNS
        table,report=load_and_engineer(path)
        assert len(table)>0 and report.rejected_rows==0

def test_generator_reproducible(tmp_path):
    a=generate_datasets(tmp_path/"a",tmp_path/"ma",seed=9,sessions=3,trades_per_session=(2,3))
    b=generate_datasets(tmp_path/"b",tmp_path/"mb",seed=9,sessions=3,trades_per_session=(2,3))
    assert open(a["injected_path"],"rb").read()==open(b["injected_path"],"rb").read()
    assert open(a["null_path"],"rb").read()==open(b["null_path"],"rb").read()
