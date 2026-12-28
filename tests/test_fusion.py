from datetime import datetime, timezone
from pathlib import Path
import json, sys
import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import fuse_flash_flood_risk as fuse
import build_native_lmrfc_ffg as ffg
import build_refs_risk as refs

UTC=timezone.utc
NOW=datetime(2026,12,28,16,40,tzinfo=UTC)

def test_retired_cycle_rejected():
    assert not refs.cycle_eligible(datetime(2026,11,3,tzinfo=UTC),NOW)

def test_periods_future_and_same_cycle():
    assert refs.forecast_leads(datetime(2026,12,28,12,tzinfo=UTC),NOW)==[3+6,15,21,27]
    assert refs.forecast_leads(datetime(2026,12,28,6,tzinfo=UTC),NOW)==[15,21,27,33]

def test_missing_duration_no_fallback():
    assert fuse.ffg_value({'duration_hr':1,'ffg_1hr':2,'ffg_in':2,'value':2},6) is None
    assert fuse.ffg_value({'duration_hr':6,'ffg_6hr':3},6)==3

def test_ffg_message_duration():
    class G:
        shortName='ffldg'; name='Flash flood guidance'; units='kg m**-2'; stepRange='0-1'; forecastTime=0
    assert not ffg.is_ffg_duration(G(),6)
    G.stepRange='0-6'
    assert ffg.is_ffg_duration(G(),6)

def test_unmatched_no_false_clear():
    from shapely.geometry import box,mapping
    g={'bounds':{'west':-91,'east':-90,'south':30,'north':31},'width':1,'height':1,'values':[1.5]}
    geom=mapping(box(-91,30,-90,31)); p=fuse.SpatialLookup([{'geometry':geom,'properties':{'ffg_1hr':1}}]); prone=fuse.SpatialLookup([{'geometry':geom,'properties':{}}])
    features, coverage=fuse.build_features(g,p,prone,6,True,.25,with_coverage=True)
    assert not features and coverage['matched_cells']==0
    p=fuse.SpatialLookup([{'geometry':geom,'properties':{'ffg_6hr':1}}]); features,coverage=fuse.build_features(g,p,prone,6,True,.25,with_coverage=True)
    assert len(features)==1 and features[0]['properties']['qpf_ffg_ratio']==1.5 and coverage['matched_cells']==1

def test_dry_cells_count_as_valid_support():
    from shapely.geometry import box,mapping
    grid={'bounds':{'west':-91,'east':-90,'south':30,'north':31},'width':1,'height':1,'values':[0.]}
    geom=mapping(box(-91,30,-90,31)); p=fuse.SpatialLookup([{'geometry':geom,'properties':{'ffg_6hr':1}}]); prone=fuse.SpatialLookup([{'geometry':geom,'properties':{}}])
    features,coverage=fuse.build_features(grid,p,prone,6,True,.25,with_coverage=True)
    assert not features and coverage['matched_cells']==1

def test_qpf_raster_preserves_clear_missing(tmp_path):
    from PIL import Image
    grid={'values':[[0,-9999,1.0]]}
    dest=tmp_path/'r.png';refs.raster(grid,dest)
    pixels=np.array(Image.open(dest))
    assert pixels[0,0,3]==0 and pixels[0,1,3]==0 and pixels[0,2,3]==255

def test_ffg_issue_guard():
    meta={'official_ffg':True,'duration_hr':6,'grib_step_range':'0-6','grib_data_date':'20261228','grib_data_time':'1200'}
    assert refs.ffg_issue(meta,NOW).hour==12
    with pytest.raises(ValueError): refs.ffg_issue({**meta,'duration_hr':1},NOW)
    with pytest.raises(ValueError): refs.ffg_issue({**meta,'grib_data_date':'20261227'},NOW)

def test_unavailable_retires_old_files(tmp_path):
    (tmp_path/'refs_qpf_p01.png').write_text('old')
    (tmp_path/'flash_flood_risk_p01.geojson').write_text('old')
    refs.unavailable(tmp_path,'test failure',NOW)
    assert not (tmp_path/'refs_qpf_p01.png').exists()
    d=json.loads((tmp_path/'periods_manifest.json').read_text());assert d['status']=='unavailable' and not d['periods']
    assert not json.loads((tmp_path/'flash_flood_risk_p01.geojson').read_text())['features']
