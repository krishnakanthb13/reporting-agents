"""
api/query.py
Handles natural language questions, delegates to the 4-stage pipeline,
and returns the synthesized data product.
"""

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import agent_pipeline

router = APIRouter(tags=["Query"])

class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000, description="Natural language business question")

@router.post("/ask")
def api_ask(req: QueryRequest):
    """Processes natural language query through the 4-stage autonomous reporting loop."""
    cleaned_query = req.query.strip()
    if not cleaned_query:
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    if len(cleaned_query) > 2000:
        raise HTTPException(status_code=400, detail="Query exceeds maximum allowed length of 2000 characters")
    
    result = agent_pipeline.run_reporting_agent(cleaned_query)
    return JSONResponse(content=result)
