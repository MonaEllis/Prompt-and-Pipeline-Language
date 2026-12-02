workflow intake(doc: Text) {
  e = extract(doc)
  l = classify(doc)
  if l.category == "billing" {
    t = escalate(e.people)
  }
}
