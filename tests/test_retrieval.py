from langchain_core.documents import Document

from paps_chatbot.retrieval.rrf import reciprocal_rank_fusion


def test_rrf_prioritizes_documents_found_by_both_rankers():
    shared = Document(page_content="Hồ sơ đăng ký khai tử", metadata={"parent_id": "shared"})
    dense_only = Document(page_content="Thông tin đăng ký hộ tịch")
    sparse_only = Document(page_content="Biểu mẫu khai tử")

    result = reciprocal_rank_fusion(
        [[dense_only, shared], [sparse_only, shared]], top_k=2, table_boost=1.0
    )

    assert result[0] == shared
    assert len(result) == 2
