"""Mission SEC GAAP observations and reported operational/segment release KPIs.

Statement periods, comparative years, non-GAAP measures and segment intercompany
sales are retained explicitly. Investor-day targets are never treated as actuals.
"""
from __future__ import annotations
from datetime import date
from io import StringIO
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor
import re
import xml.etree.ElementTree as ET
import pandas as pd
from bs4 import BeautifulSoup
from curl_cffi import requests as public_requests
from import_utils import _ensure_utils_import
from produce_sources.common import get, numeric, publish

FACTS='https://data.sec.gov/api/xbrl/companyfacts/CIK0001802974.json'
RSS='https://investors.missionproduce.com/rss/news-releases.xml'
RESULTS='https://investors.missionproduce.com/financial-information/quarterly-results/'
# The archive links FY2024 Q4 as a PDF. Use the same verified HTML release
# so the quarterly and annual columns remain readable by the table parser.
ARCHIVE_HTML_RELEASES = {
    'https://investors.missionproduce.com/static-files/4d557714-0906-43ba-9fcc-fccc13e357f1':
        'https://investors.missionproduce.com/news-releases/news-release-details/mission-producetm-announces-fiscal-2024-fourth-quarter-financial/',
}
CONCEPTS={'RevenueFromContractWithCustomerExcludingAssessedTax':'REVENUE', 'GrossProfit':'GROSS_PROFIT',
 'OperatingIncomeLoss':'OPERATING_INCOME','NetIncomeLoss':'NET_INCOME',
 'EarningsPerShareDiluted':'DILUTED_EPS','CostOfGoodsAndServicesSold':'COST_OF_SALES',
 'InterestExpense':'INTEREST_EXPENSE','InventoryNet':'INVENTORY',
 'CashAndCashEquivalentsAtCarryingValue':'CASH','LongTermDebtCurrent':'DEBT_CURRENT',
 'LongTermDebtNoncurrent':'DEBT_NONCURRENT','NetCashProvidedByUsedInOperatingActivities':'OPERATING_CASH_FLOW',
 'PaymentsToAcquirePropertyPlantAndEquipment':'CAPEX'}


def period_type(start,end):
    if not start:
        return 'INSTANT'
    days=(pd.Timestamp(end)-pd.Timestamp(start)).days
    return 'QUARTER' if 60<=days<=110 else 'ANNUAL' if 330<=days<=380 else 'YTD' if 150<=days<=310 else None


def parse_facts(payload):
    output=[]
    for concept,metric in CONCEPTS.items():
        fact=payload.get('facts',{}).get('us-gaap',{}).get(concept,{})
        for unit,values in fact.get('units',{}).items():
            if unit not in ('USD','USD/shares'):
                continue
            for r in values:
                kind=period_type(r.get('start'),r['end'])
                if not kind or r['end']<'2020-01-01' or r['end']>date.today().isoformat():
                    continue
                output.append({'DATE':r['end'],'START_DATE':r.get('start',''),'PERIOD_TYPE':kind,
                    'METRIC':metric,'SEGMENT':'Consolidated','VALUE':r['val'],'UNIT':unit,
                    'FILED_DATE':r.get('filed',''),'ACCESSION':r.get('accn',''),
                    'SOURCE':FACTS,'GAAP':True})
    d=pd.DataFrame(output)
    if d.empty:
        raise RuntimeError('Mission companyfacts has no supported observations')
    return d.sort_values(['FILED_DATE','ACCESSION']).drop_duplicates(['DATE','START_DATE','PERIOD_TYPE','METRIC','UNIT'],keep='last')


def label_metric(label,product_table=False):
    compact=re.sub(r'\s+',' ',label).lower()
    compact=compact.replace('marketing and distribution', 'marketing & distribution')
    if product_table and compact in ('avocado','blueberry','mango','prepared foods','other'):
        return 'PRODUCT_REVENUE',label.strip(),'MILLION_USD'
    segment='Consolidated'
    for name in ('Marketing & Distribution','International Farming','Blueberries','Prepared Foods'):
        if compact.startswith(name.lower()):
            segment=name;compact=compact[len(name):].strip()
            break
    if 'pounds of avocados sold' in compact:
        return 'AVOCADO_VOLUME','Marketing & Distribution','MILLION_LB'
    if 'average sales price per pound' in compact:
        return 'AVOCADO_ASP','Marketing & Distribution','USD_PER_LB'
    if 'adjusted ebitda' in compact and 'before adjustment' not in compact:
        return 'ADJUSTED_EBITDA',segment,'MILLION_USD'
    if segment!='Consolidated' and ('operating income' in compact or 'operating loss' in compact):
        return 'OPERATING_INCOME',segment,'MILLION_USD'
    if product_table and compact in ('avocado','blueberry','mango','prepared foods','other'):
        return 'PRODUCT_REVENUE',label.strip(),'MILLION_USD'
    return None


def parse_release(html,url,published=''):
    tables=pd.read_html(StringIO(html));output=[]
    for table in tables:
        table=table.fillna('').astype(str)
        product_table=table.iloc[:,0].str.lower().eq('avocado').any()
        for ri,row in table.iterrows():
            label=str(row.iloc[0]).strip()
            selected=label_metric(label,product_table)
            if not selected:
                continue
            metric,segment,unit=selected
            for col in range(1,table.shape[1]):
                cell=row.iloc[col]
                if cell.startswith('(') and col+1<table.shape[1] and row.iloc[col+1].strip()==')':
                    cell=cell+')'
                value=numeric(cell)
                if value is None or re.fullmatch(r'20\d{2}',row.iloc[col]):
                    continue
                above=re.sub(r'\s+', ' ', str(table.columns[col])+' '+' '.join(table.iloc[:ri,col]))
                years=re.findall(r'\b(20\d{2})\b',above)
                periods=re.findall(r'(Three|Six|Nine|Twelve) Months Ended ([A-Z][a-z]+ \d{1,2})',above,re.I)
                if not years or not periods:
                    continue
                length,monthday=periods[-1]
                day=pd.Timestamp(f'{monthday}, {years[-1]}').strftime('%Y-%m-%d')
                if col+1<table.shape[1] and row.iloc[col+1].strip()==')' and str(row.iloc[col]).startswith('('):
                    value=-abs(float(re.sub(r'[^\d.]','',row.iloc[col])))
                # numeric() rejects the source's split '(6.5' and ')' cells.
                kind='QUARTER' if length.lower()=='three' else 'ANNUAL' if length.lower()=='twelve' else 'YTD'
                output.append({'DATE':day,'METRIC':metric,'SEGMENT':segment,'VALUE':value,'UNIT':unit,
                               'PERIOD_TYPE':kind,'PUBLISHED_DATE':published,'SOURCE':url,'GAAP':False})
    d=pd.DataFrame(output)
    if d.empty or not {'AVOCADO_VOLUME','AVOCADO_ASP','ADJUSTED_EBITDA'}<=set(d.METRIC):
        raise RuntimeError('Mission financial release KPI table structure changed')
    # Segment sales are stated in the business-performance narrative, not the
    # avocado product table. Preserve the reported current-quarter amount only.
    quarter_end = d.loc[(d.METRIC=='AVOCADO_VOLUME') & (d.PERIOD_TYPE=='QUARTER'), 'DATE'].max()
    context = None
    for tag in BeautifulSoup(html, 'html.parser').find_all(['p','li','h1','h2','h3','h4']):
        text = re.sub(r'\s+', ' ', tag.get_text(' ', strip=True)).replace('Marketing and Distribution','Marketing & Distribution')
        if len(text)<180 and 'Business Segment Performance' in text:
            context = 'QUARTER' if 'Quarter' in text else 'ANNUAL'
        if context != 'QUARTER' or not text.startswith(('Net sales in the Marketing & Distribution segment',
                                                       'Total segment sales in the Marketing & Distribution segment')):
            continue
        amount = re.search(r'(?:to|were|of)\s+\$([\d,]+(?:\.\d+)?)\s+million', text)
        if amount:
            output.append(dict(DATE=quarter_end,METRIC='SEGMENT_REVENUE',SEGMENT='Marketing & Distribution',
                               VALUE=float(amount[1].replace(',','')),UNIT='MILLION_USD',PERIOD_TYPE='QUARTER',
                               PUBLISHED_DATE=published,SOURCE=url,GAAP=True))
            break
    d=pd.DataFrame(output)
    return d.drop_duplicates(['DATE','METRIC','SEGMENT','PERIOD_TYPE'],keep='last')


def release_get(url):
    try:
        r=public_requests.get(url,impersonate='chrome',timeout=90)
        if r.status_code!=200:
            raise RuntimeError(f'Mission investor source HTTP {r.status_code}')
        return r.text
    except Exception as exc:
        raise RuntimeError(f'Mission investor source unavailable ({type(exc).__name__})') from None


def archive_release_urls(html):
    """Discover actual earnings releases, including quarters absent from RSS."""
    result = []
    for link in BeautifulSoup(html, 'html.parser').select('a[href]'):
        title = link.get_text(' ', strip=True).lower()
        year = re.search(r'fiscal\s+(20\d{2})', title)
        if 'announces' in title and 'financial results' in title and year and int(year[1]) >= 2022:
            url = urljoin(RESULTS, link['href'])
            url = ARCHIVE_HTML_RELEASES.get(url, url)
            if url.startswith('https://investors.missionproduce.com/news-releases/'):
                result.append(url)
    if not result:
        raise RuntimeError('Mission quarterly-results archive has no supported release links')
    return list(dict.fromkeys(result))


def collect_release_vintages():
    """Keep each reported release observation and its actual publication date.

    Comparative years must not overwrite their earlier releases in this raw
    history: the dashboard needs the version available at a forecast origin.
    """
    root = ET.fromstring(release_get(RSS))
    urls = archive_release_urls(release_get(RESULTS))
    for item in root.findall('.//item'):
        title = item.findtext('title', '').lower()
        if 'financial results' in title and 'announces' in title:
            urls.append(item.findtext('link'))
    def fetch(url):
        html = release_get(url)
        published = BeautifulSoup(html, 'html.parser').select_one('.field--name-field-nir-news-date')
        if published is None:
            raise RuntimeError('Mission earnings release publication date is missing')
        try:
            return parse_release(html, url, pd.Timestamp(published.get_text(strip=True)).strftime('%Y-%m-%d'))
        except RuntimeError as exc:
            raise RuntimeError(f'{url}: {exc}') from exc
    with ThreadPoolExecutor(max_workers=4) as pool:
        frames = list(pool.map(fetch, dict.fromkeys(urls)))
    return pd.concat(frames, ignore_index=True).sort_values('PUBLISHED_DATE', kind='stable').drop_duplicates(
        ['DATE', 'METRIC', 'SEGMENT', 'PERIOD_TYPE', 'UNIT', 'PUBLISHED_DATE', 'SOURCE'], keep='last')


def collect_release_kpis():
    # Existing current-history feed keeps the latest published comparative.
    return collect_release_vintages().drop_duplicates(
        ['DATE', 'METRIC', 'SEGMENT', 'PERIOD_TYPE', 'UNIT'], keep='last')


def run():
    facts=parse_facts(get(FACTS).json())
    vintages = collect_release_vintages()
    kpis = vintages.drop_duplicates(['DATE','METRIC','SEGMENT','PERIOD_TYPE','UNIT'],keep='last')
    return (publish(facts,'MISSION_PRODUCE_FINANCIALS',keys=['DATE','START_DATE','PERIOD_TYPE','METRIC','SEGMENT','UNIT'],numeric=['VALUE'],source=FACTS,
                   note='SEC GAAP facts. Quarterly, YTD, annual and balance-sheet instant periods are distinct; latest filed comparative value replaces the same statement period.'),
            publish(kpis,'MISSION_PRODUCE_KPIS',keys=['DATE','PERIOD_TYPE','METRIC','SEGMENT','UNIT'],numeric=['VALUE'],source=RESULTS,merge=False,
                   note='Reported global M&D avocado volume/ASP per historical definition and segment context, segment total quarter revenue including other fruit, and adjusted EBITDA. Original archive fiscal2022 onward plus comparatives. Latest published comparatives retained. Current releases do not repeat the historical ASP footnote. No geographic allocations, margins or forecasts calculated upstream.'),
            publish(vintages,'MISSION_PRODUCE_KPI_VINTAGES',keys=['DATE','METRIC','SEGMENT','PERIOD_TYPE','UNIT','PUBLISHED_DATE','SOURCE'],numeric=['VALUE'],source=RESULTS,merge=False,
                    note='Raw earnings-release observations by actual publication and source, including comparative years. Earlier published values preserved for dashboard forecast-origin selection. Original releases fiscal2022 onward plus fiscal2021 comparatives; no invented earlier publication dates. Avocado volume/ASP represent global M&D operational KPIs. No forecasts or margins upstream.'))

if __name__=='__main__':
    run()
