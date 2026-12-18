import sys
ids=sys.argv[1:]
V="VALUES ?q { "+" ".join("wd:"+i for i in ids)+" }"
def sub(p,v,lab):
    return '{ SELECT ?q (GROUP_CONCAT(DISTINCT ?%s;separator=";") AS ?%s) WHERE { %s ?q wdt:%s ?x%s. ?x%s rdfs:label ?%s FILTER(lang(?%s)="en") } GROUP BY ?q }'%(lab,v,V,p,v,v,lab,lab)
q='SELECT ?r WHERE { %s OPTIONAL %s OPTIONAL %s OPTIONAL %s FILTER(BOUND(?dev)||BOUND(?lic)||BOUND(?lang)) BIND(CONCAT(STRAFTER(STR(?q),"entity/"),"|",COALESCE(?dev,""),"|",COALESCE(?lic,""),"|",COALESCE(?lang,"")) AS ?r) }'%(V,sub("P178","dev","dl"),sub("P275","lic","ll"),sub("P277","lang","pl"))
print(q)
