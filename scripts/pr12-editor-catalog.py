#!/usr/bin/env python3
"""Presentation metadata for existing bindings, never imports or mutates CMS data."""
import collections,hashlib,json,pathlib,re,subprocess
from lxml import html
ROOT=pathlib.Path(__file__).resolve().parent.parent
NAMES={'/':'Главная','/about/':'О компании','/contact/':'Контакты','/services/':'Услуги','/portfolio/':'Наши работы','/blog/':'Статьи','/news/':'Новости','/faq/':'Вопросы и ответы','/privacy/':'Политика конфиденциальности','/vakansii/':'Вакансии','/obekty/':'Типы объектов','/almaznoe-burenie/':'Алмазное бурение','/montazh-ventiliacii/':'Монтаж вентиляции','/montazh-po-proektu/':'Монтаж по проекту','/obekt-bez-gotovogo-proekta/':'Объект без готового проекта'}
ROLE={'header':'Первый экран','nav':'Навигация по странице','dialog':'Просмотр фотографий','figure':'Фотография','details':'Вопрос и ответ','section':'Содержание','article':'Содержание','main':'Содержание'}
def nodepath(node):
    parts=[]
    while node is not None and isinstance(node.tag,str):
        parts.append(f'{node.tag}[{1+len(node.xpath("preceding-sibling::"+node.tag))}]');node=node.getparent()
    return '/'+('/'.join(reversed(parts)))
def clean(text):return ' '.join(text.split())
def heading(node,default):
    tags=node.xpath('.//h2|.//h3')
    return clean(tags[0].text_content())[:100] if tags else default

def generate():
    data=json.loads(subprocess.check_output(['node','--input-type=module','-e',"import {readAcceptedBlueprint} from './scripts/pr12-cms-blueprint-decode.mjs';process.stdout.write(await readAcceptedBlueprint());"],cwd=ROOT))
    pages={};coverage=[]
    for page in data['pages']:
        route=page['path'];dist=ROOT/'apps/web/dist'/route.lstrip('/')/'index.html'
        source=dist.read_bytes();tree=html.document_fromstring(source)
        lookup={nodepath(n):n for n in tree.iter() if isinstance(n.tag,str)}
        groups=collections.OrderedDict();seen=set()
        for b in page['blocks']:
            for f in b['data']['fields']:
                if f['key'] in seen:raise ValueError('Duplicate field '+route)
                seen.add(f['key']);node=lookup.get(f['node'])
                if node is None:raise ValueError('Unmapped field '+route+' '+f['node'])
                ancestors=[node]+list(node.iterancestors())
                semantic=[a for a in ancestors if a.tag in ('section','header','nav','dialog','details','figure')]
                # Prefer the outer section so photos and CTA remain with the same heading.
                sections=[a for a in semantic if a.tag=='section']
                group=sections[-1] if sections else semantic[-1] if semantic else next(a for a in ancestors if a.tag in ('article','main'))
                key=nodepath(group)
                if key not in groups:
                    label=ROLE.get(group.tag,'Содержание')
                    if group.tag not in ('header','dialog','nav'):label=heading(group,label)
                    groups[key]={'key':hashlib.sha256((route+key).encode()).hexdigest()[:16],'label':label,'fields':[]}
                kind=f['kind'];tag=node.tag
                label={'media':'Фотография','alt':'Описание фотографии','link':'Куда ведёт ссылка'}.get(kind)
                if label is None:label='Заголовок блока' if re.fullmatch('h[1-6]',tag) else 'Текст кнопки' if tag in ('a','button') else 'Подпись к фотографии' if tag=='figcaption' else 'Текст'
                groups[key]['fields'].append({'key':f['key'],'label':label})
                coverage.append({'route':route,'field_key':f['key'],'group_key':groups[key]['key'],'kind':kind,'renderer':'scripts/pr12-cms-dom-apply.py','status':'SOURCE_MAPPED_RUNTIME_OPEN'})
        pages[route]={'name':NAMES.get(route,page['h1'][:100]),'section':'works' if route.startswith('/portfolio/obekt/') else 'articles' if route.startswith('/blog/detail/') else 'pages','groups':list(groups.values()),'count':len(seen)}
    assert len(pages)==49 and len(coverage)==2342
    out={'format':'AEROVENTA_EDITOR_CATALOG_V1','pages':pages,'protected':[{'name':'Шапка, основное меню и подвал','reason':'Общие для сайта. Изменяются отдельным согласованным выпуском с проверкой всех страниц.'},{'name':'Формы, согласия и отправка проекта до 75 МБ','reason':'Функциональные и юридические элементы. Изменяются после проверки обработчиков, согласий и доставки.'}]}
    target=ROOT/'migration/editor-catalog-v1.json';target.write_text(json.dumps(out,ensure_ascii=False,separators=(',',':'))+'\n')
    report=ROOT/'reports/BUILD4_CMS_ASTRO_COVERAGE.json';report.parent.mkdir(exist_ok=True)
    report.write_text(json.dumps({'pages':49,'fields':2342,'protected_shared_components':'EXPLICIT_NOT_CMS_MANAGED','runtime_acceptance':False,'rows':coverage},ensure_ascii=False,indent=2)+'\n')
    print('EDITOR_CATALOG_SOURCE_COVERAGE pages=49 fields=2342 groups='+str(sum(len(p['groups']) for p in pages.values())))
if __name__=='__main__':generate()
