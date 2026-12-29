"""Run in GitHub Actions. No credentials in output."""
import datetime as dt, os, re, json, html, urllib.request as net, urllib.parse as url
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET
KST=dt.timezone(dt.timedelta(hours=9))
now=dt.datetime.now(KST)
out=Path(__file__).parent/'public/news.json'
places=['서울|서대문구|강남구','부산|기장군|고리원전','대구','인천','광주광역시|광주광역|광주시청 광주광역시','대전','울산|울주군|새울원전','세종시|세종특별','경기도|(?<!한)수원|용인|평택|성남|고양시|화성시|이천시','강원|동해시|춘천|강릉|삼척|원주시','충북|충청북도|청주|충주','충남|충청남도|당진|태안|천안|보령','전북|전라북도|전주|군산|익산','전남|전라남도|영광군|여수|나주|한빛원전|신안군','경북|경상북도|경주시|울진|한울원전|월성원전|포항','경남|경상남도|창원|삼천포|하동군','제주|서귀포|추자']
def classify(title):
    found=[i for i,p in enumerate(places) if re.search(p,title)]
    if re.search('전국|국가 전력|정부는|국내 원전|전력수급 대책|국가전력망',title) or '올겨울 전력수요' in title:return ['national']
    return found or ['other']
def get(link,key=None):
    req=net.Request(link,headers={'X-ACCESS-KEY':key} if key else {})
    with net.urlopen(req,timeout=32) as r:return r.read(4000000)
from urllib.error import HTTPError
import time, random

def google_rss(feed):
    for attempt in range(3):
        try:
            root=ET.fromstring(get(feed))
            if root.findall('.//item'):
                return root
            raise ValueError('empty feed')
        except (OSError, ET.ParseError, ValueError) as exc:
            delay=15*2**attempt + random.randint(0,5)
            if isinstance(exc,HTTPError):
                print('Google RSS HTTP',exc.code)
                if exc.code not in (429,500,502,503,504):break
                retry=exc.headers.get('Retry-After') if exc.headers else None
                if retry:
                    if not retry.isdigit() or int(retry)>60:break
                    delay=max(delay,int(retry))
            if attempt==2:break
            time.sleep(delay)
    print('Google RSS unavailable; trying ministry RSS.')
    return None

primary_ok=True
def fetch():
    global primary_ok
    key=os.getenv('NEWSDATA_API_KEY')
    if key:
        for term in ['정전','전력수급','원전','송전망','태양광','해상풍력']:
            obj=json.loads(get('https://newsdata.io/api/2/news?'+url.urlencode(dict(q=term,language='ko',country='kr')),key))
            if obj.get('status')!='success':raise ValueError('API status')
            for a in obj['results']:
                yield a['title'],a.get('source_name') or a['source_id'],a['pubDate'],a['link']
    else:
        query='정전 OR 송전망 OR 원전 OR 전력수급 OR 해상풍력 OR 태양광발전 when:7d'
        feed='https://news.google.com/rss/search?'+url.urlencode(dict(q=query,hl='ko',gl='KR',ceid='KR:ko'))
        root=google_rss(feed)
        primary_ok=root is not None
        for x in (root.findall('.//item') if primary_ok else []):
            press=x.findtext('source') or '매체 미확인'
            yield (x.findtext('title') or '').removesuffix(' - '+press),press,x.findtext('pubDate'),x.findtext('link')
        try:root=ET.fromstring(get('https://www.mcee.go.kr/home/web/board/rss.do?menuId=10598&boardMasterId=939'))
        except Exception:return
        items=root.findall('.//item')
        if not items:return
        for x in items:
            yield x.findtext('title'),'기후에너지환경부',x.findtext('pubDate') or x.findtext('{http://purl.org/dc/elements/1.1/}date'),url.urljoin('https://www.mcee.go.kr',x.findtext('link') or '')
def build(rows,archive=False):
    result=[];seen=set()
    for title,press,stamp,link in rows:
        title=html.unescape(re.sub('<[^>]*>','',title or '')).strip()
        if not re.search('변압기|정전|전력|원전|발전소|송전|태양광|풍력|변전소',title) or re.search('주가|관련주|정전협정|정전기',title):continue
        if re.search('체코|두코바니|우크라이나|일본|미국|중국|러시아|전쟁|종전|휴전|주가|특징주|정전협정|정전기|정전용량',title):continue
        if not stamp or not link or not link.startswith('https://') or not url.urlsplit(link).hostname:continue
        try:t=dt.datetime.fromisoformat(stamp)
        except ValueError:
            try:t=parsedate_to_datetime(stamp)
            except Exception:continue
        if not t.tzinfo:t=t.replace(tzinfo=dt.timezone.utc if os.getenv('NEWSDATA_API_KEY') else KST)
        if not archive and not dt.timedelta()<=now-t<=dt.timedelta(days=7):continue
        link=re.sub(';jsessionid=[^?]+','',link)
        sig=re.sub(r'\W','',title)
        if sig in seen or link in seen:continue
        seen.update([sig,link])
        result.append(dict(title=title,press=press,date=t.astimezone(KST).strftime('%Y-%m-%d %H:%M'),url=link,regions=classify(title)))
    return sorted(result,key=lambda a:a['date'],reverse=True)
if __name__=='__main__':
    import sys
    archive='--archive' in sys.argv
    rows=json.loads(Path('archive.json').read_text('utf8')) if archive else fetch()
    items=build(rows,archive)
    if not primary_ok:
        previous=out.parent.parent/'news.json'
        old=json.loads(previous.read_text('utf8')) if previous.exists() else {}
        if not items and old.get('items'):
            out.write_bytes(previous.read_bytes())
            print('Kept last successful publication:',old['updated'])
            raise SystemExit(0)
        if items:
            cached=[(a['title'],a['press'],a['date'],a['url']) for a in old.get('items',[])]
            fresh=[(a['title'],a['press'],a['date'],a['url']) for a in items]
            items=build(fresh+cached)
    if not items:raise SystemExit('No matching results. Keep previous publication.')
    source='기사 보관본 · 제목은 내용 요약' if archive else ('NewsData.io · 지연 가능' if os.getenv('NEWSDATA_API_KEY') else 'Google 뉴스 RSS · 정부 RSS 보조')
    if not primary_ok:source='기후에너지환경부 RSS · 기존 기사 포함'
    out.write_text(json.dumps(dict(source=source,updated=now.strftime('%Y-%m-%d %H:%M'),items=items),ensure_ascii=False),'utf8')
    print(source,len(items))
