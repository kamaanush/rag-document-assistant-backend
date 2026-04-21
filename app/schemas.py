from pydantic import BaseModel
from typing import Optional


class QueryRequest(BaseModel):
    question: str
    document_id: Optional[int] = None