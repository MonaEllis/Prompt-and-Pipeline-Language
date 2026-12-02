# Declarations available to every generated workflow
type Summary  { text: Text, sentiment: "positive" | "neutral" | "negative" }
type Entities { people: Text, orgs: Text }
type Label    { category: "billing" | "technical" | "other", confidence: Float }
type Ticket   { id: Text, priority: Int }
type Critique { feedback: Text, score: Int }

step summarize(doc: Text) -> Summary retry 2
step extract(doc: Text) -> Entities
step classify(doc: Text) -> Label retry 1
step escalate(doc: Text) -> Ticket
step critique(draft: Text) -> Critique
step rewrite(draft: Text, feedback: Text) -> Text
