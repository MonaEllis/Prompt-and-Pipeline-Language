workflow support(doc: Text) {
  s = summarize(doc)
  if s.sentiment == "negative" {
    t = escalate(doc)
  } else {
    l = classify(s.text)
  }
}
