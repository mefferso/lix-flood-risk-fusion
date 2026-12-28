#!/usr/bin/env python3
"""Build a fail-closed 6 h REFS LPMM/official FFG comparison using WxAnalysis.

A localized probability matched mean is an amount, not an ensemble maximum,
probability of exceedance or calibrated flood probability. No HREF fallback.
"""
from __future__ import annotations
import argparse, json, math, subprocess, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from scipy.spatial import cKDTree
import fuse_flash_flood_risk as fuse

UTC=timezone.utc
HOUR=timedelta(hours=1)
MAX_RUN_AGE=18*HOUR
MAX_FFG_AGE=12*HOUR
PARAM='refs_qpf_lpmm_6h'
STAT='localized_probability_matched_mean'
MODEL_LABEL='REFS 6-hour LPMM'
BOUNDS=(-94.15,28.70,-87.80,35.20)


def utc(value):
    dt=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if dt.tzinfo is None:
        raise ValueError('Timestamp is missing its time zone')
    return dt.astimezone(UTC)


def cycle_eligible(cycle,now):
    return timedelta(0)<=now-cycle<=MAX_RUN_AGE


def forecast_leads(cycle,now):
    # REFS native 6-hour amounts end every three hours. Anchor to the
    # latest three-hour UTC boundary; four contiguous exact windows.
    start=now.replace(hour=now.hour-now.hour%3,minute=0,second=0,microsecond=0)
    first=int((start-cycle)/HOUR)+6
    return [first+6*i for i in range(4)]


def ffg_issue(meta,now):
    if meta.get('official_ffg') is not True or meta.get('duration_hr')!=6 or meta.get('grib_step_range')!='0-6':
        raise ValueError('Official exact 6-hour FFG required')
    issue=datetime.strptime(str(meta['grib_data_date'])+str(meta['grib_data_time']).zfill(4),'%Y%m%d%H%M').replace(tzinfo=UTC)
    if not timedelta(0)<=now-issue<=MAX_FFG_AGE:
        raise ValueError('Official 6-hour FFG is expired or future dated')
    return issue


def validate_field(attrs,cycle,lead):
    expected={'model':'refs','parameter':PARAM,'ensemble_product_family':'lpmm','ensemble_statistic':STAT,
              'units':'kg m**-2','qc':'pass','ensemble_membership_status':'scheduled_count','grib_mnemonic':'APCP','step_type':'accum'}
    if any(attrs.get(k)!=v for k,v in expected.items()):
        raise ValueError('REFS field identity, units or QC mismatch')
    if utc(attrs['initialization'])!=cycle or utc(attrs['interval_start'])!=cycle+(lead-6)*HOUR or utc(attrs['interval_end'])!=cycle+lead*HOUR:
        raise ValueError('REFS accumulation clock mismatch')
    if int(attrs['ensemble_member_count'])!=int(attrs['ensemble_planned_member_count']):
        raise ValueError('REFS member count differs from scheduled count')


def retrieve(root,cycle,leads):
    cmd=['wxanalysis','--models','refs','--package','refs','--parameters',PARAM,'--exact',f'refs={cycle.isoformat()}',
         '--leads',','.join(map(str,leads)),'--domain=-94.65,28.25,-87.35,35.65','--download-mib','100','--output',str(root)]
    subprocess.run(cmd,check=True,timeout=300)
    return fuse.read_json(str(root/'manifest.json'))


def regular_grid(lon,lat,values):
    # Nearest source grid cell on a ~3 km geographic grid; no smoothing
    # or extrapolation outside the padded source domain or into masked data.
    w,s,e,n=BOUNDS
    width=math.ceil((e-w)/.03);height=math.ceil((n-s)/.027)
    gx,gy=np.meshgrid(w+(np.arange(width)+.5)*(e-w)/width,n-(np.arange(height)+.5)*(n-s)/height)
    coords=np.isfinite(lon)&np.isfinite(lat)
    scale=np.cos(np.deg2rad((s+n)/2))
    tree=cKDTree(np.column_stack([lon[coords]*scale,lat[coords]]))
    dist,idx=tree.query(np.column_stack([gx.ravel()*scale,gy.ravel()]))
    out=values[coords][idx].astype(float)
    out[(dist>.036)|~np.isfinite(out)]=np.nan
    return {'bounds':{'west':w,'south':s,'east':e,'north':n},'width':width,'height':height,
            'missing':-9999,'values':np.where(np.isfinite(out),out,-9999).reshape(height,width).tolist()}


def read_grids(root,manifest,cycle,leads):
    import xarray as xr
    output=[]
    for lead in leads:
        reports=[r for r in manifest['products'] if r['model']=='refs' and r['product']=='ensemble_lpmm' and r['lead_hour']==lead]
        if len(reports)!=1 or reports[0]['status']!='complete' or not reports[0].get('grid_file'):
            raise ValueError(f'Incomplete exact REFS f{lead:02d} product')
        r=reports[0]
        with xr.open_dataset(root/r['grid_file']) as ds:
            da=ds[PARAM];validate_field(da.attrs,cycle,lead)
            values=np.asarray(da.values,dtype=float)
            if not np.isfinite(values).any() or np.any(values[np.isfinite(values)]<0):
                raise ValueError('Invalid negative or missing REFS precipitation')
            grid=regular_grid(ds.longitude.values,ds.latitude.values,values/25.4)
            output.append((grid,r,dict(da.attrs)))
    return output


def raster(grid,path):
    arr=np.asarray(grid['values'],dtype=float); arr[(arr<.01)|~np.isfinite(arr)]=np.nan
    levels=[.01,.1,.25,.5,1,2,3,5,8,100]
    cmap=ListedColormap(['#d9f0a3','#addd8e','#78c679','#31a354','#006837','#2c7fb8','#253494','#762a83','#d73027'])
    cmap=cmap.with_extremes(bad=(0,0,0,0))
    plt.imsave(path,cmap(BoundaryNorm(levels,cmap.N)(np.ma.masked_invalid(arr))),origin='upper')


def unavailable(out,reason,now):
    # Clear all previous valid products, including legacy paths. A new
    # timestamp does not make an old forecast fresh.
    doc={'schema_version':2,'status':'unavailable','reason':str(reason),'generated_utc':now.isoformat(),
         'model':'REFS','statistic':STAT,'duration_hr':6,'periods':[]}
    for path in out.glob('flash_flood_risk*.geojson'):
        fuse.write_json(path,{'type':'FeatureCollection','metadata':doc,'features':[]})
    for path in out.glob('refs_qpf_p*.png'): path.unlink()
    fuse.write_json(out/'manifest.json',doc)
    fuse.write_json(out/'periods_manifest.json',doc)
    fuse.log(f'Forecast unavailable: {reason}')


def build(out,ffg_path,prone_path,now):
    ffg=fuse.read_json(str(ffg_path)); meta=ffg['metadata'];issue=ffg_issue(meta,now)
    lookup=fuse.SpatialLookup(ffg['features']);prone=fuse.SpatialLookup(fuse.load_fc(str(prone_path)))
    if not lookup.geoms or not prone.geoms: raise ValueError('Missing FFG or flood-prone geometries')
    candidate=now.replace(hour=now.hour-now.hour%6,minute=0,second=0,microsecond=0)
    with tempfile.TemporaryDirectory(prefix='refs-fusion-') as td:
        selected=None;failures=[]
        for index in range(4):
            cycle=candidate-index*6*HOUR
            if not cycle_eligible(cycle,now): continue
            leads=forecast_leads(cycle,now)
            if min(leads)<6 or max(leads)>60: continue
            root=Path(td)/str(index)
            try:
                manifest=retrieve(root,cycle,leads)
                grids=read_grids(root,manifest,cycle,leads)
                selected=(cycle,leads,grids);break
            except Exception as exc:
                failures.append(f'{cycle.isoformat()}: {exc}')
        if selected is None: raise RuntimeError('No complete fresh REFS cycle: '+'; '.join(failures))
        cycle,leads,grids=selected
        periods=[]
        for i,(lead,(grid,report,attrs)) in enumerate(zip(leads,grids),1):
            start=cycle+(lead-6)*HOUR; end=cycle+lead*HOUR
            raw,cov=fuse.build_features(grid,lookup,prone,6,True,.25,with_coverage=True)
            if not cov['matched_cells']: raise ValueError('No collocated valid six-hour QPF and FFG cells')
            suffix=f'p{i:02d}'
            png=out/f'refs_qpf_{suffix}.png'; raster(grid,png)
            layer={'id':f'{cycle:%Y%m%d%H}_lpmm_f{lead:02d}_a06','periodLabel':f'{MODEL_LABEL} F{lead-6:02d}–F{lead:02d}',
                   'runLabel':f'{cycle:%Y%m%d %H}Z','validTimeUTC':end.isoformat(),
                   'rasterUrl':f'data/{png.name}','rasterBounds':grid['bounds']}
            dissolved=fuse.dissolve_features(raw,layer)
            info={'schema_version':2,'status':'available','model':'REFS','statistic':STAT,'duration_hr':6,
                  'initialization_utc':cycle.isoformat(),'valid_start_utc':start.isoformat(),'valid_end_utc':end.isoformat(),
                  'ffg_issue_utc':issue.isoformat(),'ffg_source':meta['source_url'],'qpf_source':report['source'],
                  'member_count':int(attrs['ensemble_member_count']),'inventory_sha256':report['inventory_sha256'],
                  'source_object':report['grib_object'],'coverage':cov,'qpf_max_in':round(float(np.max(grid['values'])),3),
                  'method':'Nearest native REFS LPMM QPF divided by exact 6-hour WPC FFG in flood-prone cells; not flood probability',
                  'qpf_layer':layer}
            risk=out/f'flash_flood_risk_{suffix}.geojson'; rawpath=out/f'flash_flood_risk_raw_cells_{suffix}.geojson'
            for path,features in [(risk,dissolved),(rawpath,raw)]:
                fuse.write_json(path,{'type':'FeatureCollection','metadata':info,'features':features})
            if i==1:
                fuse.write_json(out/'flash_flood_risk.geojson',fuse.read_json(str(risk)))
                fuse.write_json(out/'flash_flood_risk_raw_cells.geojson',fuse.read_json(str(rawpath)))
            periods.append({**info,'period_index':i,'forecast_hour':lead,'href_run':layer['runLabel'],'href_period':layer['periodLabel'],
                'risk_url':f'data/{risk.name}','raw_url':f'data/{rawpath.name}','risk_feature_count':len(dissolved),'raw_cell_count':len(raw)})
        doc={'schema_version':2,'status':'available','generated_utc':datetime.now(UTC).isoformat(),'model':'REFS','statistic':STAT,
             'initialization_utc':cycle.isoformat(),'ffg_issue_utc':issue.isoformat(),'duration_hr':6,'periods':periods,'fallback_reasons':failures}
        fuse.write_json(out/'manifest.json',doc);fuse.write_json(out/'periods_manifest.json',doc)
        fuse.log(f'Published {len(periods)} REFS periods from {cycle.isoformat()}, FFG {issue.isoformat()}')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',type=Path,default=Path('docs/data'));parser.add_argument('--ffg',type=Path,default=Path('data/ffg/ffg.geojson'));parser.add_argument('--flood-prone',type=Path,default=Path('data/flood_prone/flood_prone.geojson'))
    args=parser.parse_args();args.out_dir.mkdir(parents=True,exist_ok=True);now=datetime.now(UTC)
    try: build(args.out_dir,args.ffg,args.flood_prone,now)
    except Exception as exc: unavailable(args.out_dir,exc,now)

if __name__=='__main__':main()
