from typing import Literal, get_args

from pydantic import BaseModel, Field

Category = Literal[
    "delivery_delay", "lost_parcel", "damaged_item", "refund_status", "address_change",
    "cancellation", "cod_payment", "other", "not_a_complaint",
]
CATEGORIES: list[str] = list(get_args(Category))


class Classification(BaseModel):
    """What we require from the LLM. Anything else is rejected and retried."""
    category: Category
    urgency: Literal["low", "medium", "high"]
    sentiment: Literal["angry", "frustrated", "neutral", "positive"]
    needs_human: bool
    confidence: float = Field(ge=0, le=1)
    reason: str


class PolicyAnswer(BaseModel):
    """What the LLM must return when answering from the policy."""
    answer: str
    covered: bool                 # false = the policy excerpts do not answer the question
    citations: list[str] = []     # labels of the excerpts used, e.g. ["5.3", "5.4"]


class AgentAnswer(BaseModel):
    """The customer reply written by the answer step (JSON mode)."""
    answer: str
    covered: bool                       # false: the evidence does not answer it, so a human must
    needs_customer_input: bool = False  # true: the reply asks the customer for something
    citations: list[str] = []
