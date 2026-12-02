type Out { text: Text }
step slow(doc: Text) -> Out retry 9
workflow bad(doc: Text) {
  o = slow(doc)
}
