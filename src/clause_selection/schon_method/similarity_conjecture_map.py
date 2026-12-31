import json

import numpy as np

from clause_selection.schon_method.helper import load_embeddings

from .conjecture_to_embedding import conjecture_to_embedding_vec


def similarity_conjecture_word(conjecture_vector, word, numberbatch):
    if word in numberbatch:
        word_vec = numberbatch[word]
        similarity = np.dot(conjecture_vector, word_vec) / (
                np.linalg.norm(conjecture_vector) * np.linalg.norm(word_vec))
        return similarity
    else:
        print(f" \"{word}\" not found in numberbatch")

def create_conjecture_similarity_map(conjecture, numberbatch, as_cn_path):
    conjecture_embedding = conjecture_to_embedding_vec(conjecture, numberbatch, as_cn_path)
    conjecture_vector = conjecture_embedding[0]
    keys = numberbatch.index_to_key
    similarity_vocab = {key: similarity_conjecture_word(conjecture_vector, key, numberbatch) for key in keys}
    return similarity_vocab


def reformat_key_to_adimen_symbols(similarity_vocab, as_cn_path):
    new_similarity_vocab = {}
    with open(as_cn_path, 'r') as file:
        data = json.load(file)
    for key, value in similarity_vocab.items():
        matching_keys = [as_key for as_key, as_value in data.items() if key == as_value[0]]
        for matching_key in matching_keys:
            new_similarity_vocab[matching_key] = value
    return new_similarity_vocab


def get_formatted_conjecture_map(conjecture, numberbatch, as_cn_path):
    vocab = create_conjecture_similarity_map(conjecture, numberbatch, as_cn_path)
    vocab = reformat_key_to_adimen_symbols(vocab, as_cn_path)
    return vocab


if __name__ == "__main__":
    print("Loading numberbatch...   (can take some time)")
    from clause_selection.schon_method import DEFAULT_MAPPING_PATH

    as_cn_path = DEFAULT_MAPPING_PATH
    numberbatch = load_embeddings()
    conjecture = "fof(nounHyponymPattern10001, conjecture, ?[X1]:(p__d__instance(X1,c__Entity)&p__d__instance(X1,c__Physical)))."

    # vocab = create_conjecture_similarity_map(conjecture, numberbatch, as_cn_path)
    # vocab = reformat_key_to_adimen_symbols(vocab, as_cn_path)
    print(get_formatted_conjecture_map(conjecture, numberbatch, as_cn_path))
