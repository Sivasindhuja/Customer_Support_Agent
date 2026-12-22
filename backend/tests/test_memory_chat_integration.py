from app.services.chat.rag_chat import RAGChatService
from app.services.memory.repository import MemoryRepository
from app.services.memory.types import MemoryCreate, MemoryType, MemoryStatus


class FakeLLMResp:
    def __init__(self, content="ok"):
        self.content = content
        self.provider = "mock"
        self.model = "mock-model"
        self.fallback_used = False
        self.raw = {}


class CapturingLLM:
    def __init__(self):
        self.last_messages = None

    def generate(self, messages, **kwargs):
        self.last_messages = messages
        return FakeLLMResp("Thanks, I can help with that.")


class EmptyRetrieval:
    def search(self, db, query, top_k=5, approved_only=True):
        return []


def test_chat_includes_active_customer_memory_in_llm_context(db_session):
    # find seeded user+customer
    from app.models.entities import User, Customer
    user = db_session.query(User).filter(User.email == "customer@example.com").first()
    assert user is not None
    customer = db_session.query(Customer).filter(Customer.user_id == user.id).first()
    assert customer is not None

    repo = MemoryRepository(db_session)
    repo.create(MemoryCreate(
        customer_id=customer.id,
        memory_type=MemoryType.SEMANTIC,
        memory_key="pref:contact",
        content="Prefers email updates about shipping delays.",
        status=MemoryStatus.ACTIVE,
        source_type="test",
        source_id="t1",
        actor_type="system",
    ))

    llm = CapturingLLM()
    svc = RAGChatService(retrieval_service=EmptyRetrieval(), llm_service=llm)
    result = svc.answer(db_session, user=user, message_text="Any update on my preferences?", conversation_id=None)

    assert llm.last_messages is not None
    joined = "\n".join(m.content for m in llm.last_messages)
    assert "Prefers email updates about shipping delays." in joined
    assert "Customer memory context" in joined
    assert result["assistant_message"] is not None
