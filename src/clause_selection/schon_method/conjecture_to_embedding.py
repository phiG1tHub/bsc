import json
import re

import numpy as np


def conjecture_to_embedding_vec(conjecture, embeddings, as_cn_mapping_path):
    # conjecture input looks like this
    # fof(nounHyponymPattern10001, conjecture, ?[X1]:(p__d__instance(X1,c__Entity)&p__d__instance(X1,c__Physical))).
    if "conjecture" not in conjecture:
        raise Exception("no conjecture given")
    # content = ['p__d__instance', 'c__Entity', 'p__d__instance', 'c__Physical']
    #print("conjecture found: {}".format(conjecture))
    if "axiom," in conjecture:
        print("background knowledge found, extracting conjecture")
        #we have preselected knowledge in addition to the conjecture so we have to isolate the conjecture
        conjecture_list = conjecture.split("\n")
        for c in conjecture_list:
            if "conjecture" in c and c.endswith("."):
                conjecture = c

    print("conjecture extracted: {}".format(conjecture))
    contents = _extract_relevant(conjecture)
    print("contents: {}".format(contents))
    # mapped_content = ['instance', 'entity', 'instance', 'physical']
    mapped_contents, selected_count, mapping_percentage = _map_content(contents, as_cn_mapping_path)
    print("mapped_contents: {}".format(mapped_contents))
    print(f"Unique mapped percentage: {mapping_percentage * 100}%.")
    if mapping_percentage == 0:
        raise Exception("0% mapped. No embedding!")
    embedded_contents = _embed_content(mapped_contents, embeddings)
    summed_embedding = np.sum(embedded_contents, axis=0)
    resulting_embedding = summed_embedding / selected_count
    return resulting_embedding, mapping_percentage


def _extract_relevant(conjecture):
    conjecture = conjecture.split('file(')[0].split('conjecture')[1]
    #conjecture = conjecture.split('conjecture', 1)[1]
    contents = re.split('[^A-Za-z0-9_]', conjecture)
    contents = list(filter(None, contents))
    contents = {word for word in contents if not word[0].isupper()}
    return contents


def _map_content(contents, as_cn_mapping_path):
    result = []
    content_len = len(contents)
    selected_count = 0
    with open(as_cn_mapping_path, 'r') as file:
        data = json.load(file)
    for word in contents:
        if word in data:
            word = data[word][0]
            result.append(word)
            selected_count += 1
    if content_len > 0:
        mapping_percentage = selected_count / content_len
    else:
        mapping_percentage = -1
    return result, selected_count, mapping_percentage


def _embed_content(contents, embeddings):
    result = []
    for content in contents:
        embedding = embeddings[content]
        result.append(embedding)
    return result

# ???
def sum_up_embeddings(embeddings):
    result = []
    vec_size = len(embeddings[0])
    embeddings_size = len(embeddings)
    for vec_index in range(vec_size):
        added = sum(embeddings[i][vec_index] for i in range(embeddings_size))
        result.append(added)
    return result


if __name__ == "__main__":
    # print("Loading numberbatch...   (can take some time)")
    # as_cn_path = "embeddings/as_cn_mapping_test.json"
    # numberbatch_path_new = './embeddings/numberbatch_adimen.txt'
    # # numberbatch_new = load_mapping()
    #
    conjecture = "fof(nounHyponymPattern10001, conjecture, ?[X1]:(p__d__instance(X1,c__Entity)&p__d__instance(X1,c__Physical)))."
    print(_extract_relevant(conjecture))
    # print(_map_content(_extract_relevant(conjecture), as_cn_path))

    # res_new = conjecture_to_embedding(conjecture, numberbatch_new, as_cn_path)
    # # res_old = conjecture_to_embedding(conjecture, numberbatch_old, as_cn_path)
    # # print(f"old Vector: {res_old}")
    # print(f"new Vector: {res_new}")
    # print(numberbatch_new.similarity("punching", "bank"))
    # vec1 = numberbatch_new['punching']
    # vec2 = numberbatch_new['bank']
    # similarity = np.dot(res_new[0], vec2) / (np.linalg.norm(res_new[0]) * np.linalg.norm(vec2))
    # print(similarity)
