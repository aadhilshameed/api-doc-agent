from pydantic import BaseModel, Field

from api_doc_agent.doc_entry import DocEntry   # shared with the single agent


#Plan - terra model response
class DroppedFile(BaseModel):
    path: str = Field(description="the file path exactly as given")
    reason: str = Field(description="why this file is not part of the public API")

class PlanOutput(BaseModel):
    dropped: list[DroppedFile]


#worker - Luna, one call per batch
class WorkerOutput(BaseModel):
    documented_items: list[DocEntry]
