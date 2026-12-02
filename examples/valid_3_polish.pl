workflow polish(draft: Text) {
  c = critique(draft)
  if c.score < 7 {
    r = rewrite(draft, c.feedback)
  }
}
