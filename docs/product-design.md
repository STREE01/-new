# EduForge408 Product Design

## Positioning

EduForge408 is a diagnosis-driven 408 learning loop, not a generic AI chatbot.

The core claim:

> The system identifies the missing prerequisite or misconception behind a learner's answer, explains with textbook evidence, asks targeted follow-up questions, verifies mastery, and schedules the next action.

## Why This Is Original

Open-source projects inspired the system design, but the implementation is independent:

- DeepTutor inspired the product shell idea.
- PageIndexTutor inspired the multi-agent diagnosis workflow.
- OpenMAIC inspired page-image and PDF asset handling.
- Studyield inspired knowledge-base ingestion.

EduForge408 defines its own domain, data schema, retrieval flow, diagnosis model, and product narrative.

## First Scene

Subject scope:

- Data Structure
- Computer Network

Interaction flow:

1. Learner asks a 408 question.
2. System searches textbook evidence.
3. System shows source book and PDF page.
4. System gives explanation.
5. System asks one follow-up question.
6. Learner answers.
7. System labels possible misconception and recommends next action.

## Data Contract

Knowledge chunk:

```json
{
  "chunk_id": "computer_network_xiexiren_7_p0234_c001",
  "book_id": "computer_network_xiexiren_7",
  "pdf_page": 234,
  "text": "...",
  "page_image": "pages/page_0234.png",
  "knowledge_points": []
}
```

Layout block:

```json
{
  "block_id": "computer_network_xiexiren_7_p0234_b0003",
  "book_id": "computer_network_xiexiren_7",
  "pdf_page": 234,
  "type": "text",
  "text": "...",
  "bbox": [72, 120, 520, 260],
  "source": "pymupdf_layout_dict"
}
```

Learner diagnosis:

```json
{
  "question": "...",
  "student_answer": "...",
  "possible_weakness": "...",
  "followup_question": "...",
  "next_action": "..."
}
```

## MVP Success Criteria

- A learner can search a 408 concept and see textbook page evidence.
- The system can return page images for source traceability.
- The system can produce a follow-up question from retrieved evidence.
- The system can produce a basic diagnosis from a learner answer.
- All records keep `book_id` and `pdf_page`.
