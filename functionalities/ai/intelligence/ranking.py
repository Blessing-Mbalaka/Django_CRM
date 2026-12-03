"""Scoped BM25 and optional Monte Carlo dropout semantic retrieval."""
import math
import re
from collections import Counter

TOKEN = re.compile(r'[a-z0-9]+')

def tokens(text):
    return TOKEN.findall(text.lower())

def bm25(query, texts):
    docs = [Counter(tokens(text)) for text in texts]
    lengths = [sum(doc.values()) for doc in docs]
    avg = sum(lengths)/max(len(docs),1) or 1
    terms = set(tokens(query))
    frequencies = {term:sum(term in item for item in docs) for term in terms}
    scores = []
    for doc,length in zip(docs,lengths):
        score = 0.0
        for term in terms:
            frequency = frequencies[term]
            idf = math.log(1+(len(docs)-frequency+.5)/(frequency+.5))
            tf = doc[term]
            score += idf*tf*2.2/(tf+1.2*(.25+.75*length/avg))
        scores.append(score)
    return scores

