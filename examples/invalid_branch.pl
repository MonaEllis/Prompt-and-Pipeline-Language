workflow bad(doc: Text) {
  s = summarize(doc)
  if s.sentiment == "angry" {
    t = escalate(doc)
  }
}
