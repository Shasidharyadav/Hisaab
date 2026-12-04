"""Optional shop-scoped product suggestions. Never resolves a mutation automatically."""
import hashlib, math, os
MODEL='gemini-embedding-001'
DIM=768

def fingerprint(name):
    return hashlib.sha256((MODEL+'\0'+str(DIM)+'\0'+name).encode()).hexdigest()

def embedding(text,task):
    from google import genai
    from google.genai import types
    client=genai.Client(vertexai=True,project=os.environ['GOOGLE_CLOUD_PROJECT'],location=os.getenv('HISAAB_EMBEDDING_LOCATION','us-central1'),http_options=types.HttpOptions(timeout=20000))
    try:
        result=client.models.embed_content(model=MODEL,contents=text,config=types.EmbedContentConfig(task_type=task,output_dimensionality=DIM))
        values=list(result.embeddings[0].values)
        if len(values)!=DIM or not all(math.isfinite(x) for x in values):raise ValueError('Invalid embedding')
        return values
    finally:client.close()

def suggestions(store,query,products):
    from google.cloud.firestore_v1.vector import Vector
    from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
    # Product names only. Never embed balances, customer identity or financial history.
    vector=Vector(embedding(query,'RETRIEVAL_QUERY'))
    hits=store.col('product_vectors').find_nearest(vector_field='embedding',query_vector=vector,distance_measure=DistanceMeasure.COSINE,limit=5).get(timeout=10)
    current={p['id']:p for p in products}
    out=[]
    for doc in hits:
        row=current.get(doc.id)
        if row and doc.to_dict().get('fingerprint')==fingerprint(row['name']):
            out.append({'id':row['id'],'name':row['name'],'unit':row['unit']})
    return out
