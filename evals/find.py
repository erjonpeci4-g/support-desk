"""Does the search show the right policy?  python -m evals.find dev"""
import sys
from desk.embed import Embedder
from desk.search import Search
from desk.router import Router
from desk.shop import Policies
from evals.data import questions
from questions.build import T
E=Embedder(8);P=Policies();R=Router();S=Search(E);book=P.all()
WANT={"sale_return":"returns","gold_return":"returns","swap":"exchanges","overnight":"delivery","klarna":"payment","total":"gifts","abroad":"delivery_abroad","abroad_not":"delivery_abroad","code_sale":"codes","code_age":"codes","price_fall":"prices","match_sale":"prices","never":"returns","silver":"club","letters":"gifts","later_fault":"faulty","cancel_order":"order_changes","change_order":"order_changes","address_order":"order_changes","return_order":"returns","damage_order":"faulty","price_match_after":"prices"}
qs=[(q,WANT.get(q["topic"]) or T.get(q["topic"],{}).get("policy")) for q in questions(sys.argv[1]) if not q["person"]]
qs=[(q,w) for q,w in qs if w]
V=E([q["text"] for q,_ in qs])
got=[S(q["text"],v,book,8,R.policy(R.topic(v,q["text"]))) for (q,_),v in zip(qs,V)]
for k in (1,2,3,4,5,6,8): print(k, round(sum(w in g[:k] for (_,w),g in zip(qs,got))/len(qs),3), end="  ")
print(); [print(q["topic"],"|",q["text"],"|",g[:4]) for (q,w),g in list(zip(qs,got)) if w not in g[:4]][:25]
