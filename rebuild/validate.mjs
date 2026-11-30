#!/usr/bin/env node
/**
 * Structural/editorial lint for Backword dictionary JSON shards.
 * Usage: node rebuild/validate.mjs <shard.json> [<shard.json> ...]
 *
 * This is a conservative lint, not a substitute for human review.
 */
import fs from 'node:fs'

const problems = []
const seenWords = new Set()
const seenSenseIds = new Set()
const normalize = (s) => String(s ?? '').normalize('NFKC').toLowerCase().trim()
const tokenise = (s) => normalize(s).match(/[a-z]+(?:'[a-z]+)?/g) ?? []
const add = (file, word, issue) => problems.push({ file, word, issue })

for (const file of process.argv.slice(2)) {
  let rows
  try { rows = JSON.parse(fs.readFileSync(file, 'utf8')) }
  catch (error) { add(file, '-', `invalid JSON: ${error.message}`); continue }
  if (!Array.isArray(rows)) { add(file, '-', 'shard must be a JSON array'); continue }

  for (const entry of rows) {
    const word = normalize(entry?.word)
    const label = word || '(missing word)'
    if (!word || !/^[a-z]+(?:['-][a-z]+)*$/.test(word)) add(file, label, 'headword is missing or not a plain English word form')
    if (seenWords.has(word)) add(file, label, 'duplicate headword across supplied shards')
    seenWords.add(word)
    if (entry?.normalizedAnswer !== String(entry?.word ?? '').toUpperCase()) add(file, label, 'normalizedAnswer does not match uppercase headword')
    if (!Array.isArray(entry?.spellingVariants) || !Array.isArray(entry?.senses) || entry.senses.length === 0) add(file, label, 'missing spellingVariants or senses')

    const seenDefinitions = new Set()
    for (const sense of entry?.senses ?? []) {
      const id = String(sense?.id ?? '')
      const definition = String(sense?.definition ?? '').trim()
      const key = normalize(definition).replace(/[^a-z0-9 ]/g, '').replace(/\s+/g, ' ')
      if (!id || seenSenseIds.has(id)) add(file, label, 'missing or duplicate sense id')
      seenSenseIds.add(id)
      if (!definition || definition.length < 12) add(file, label, 'definition is empty or too short')
      if (seenDefinitions.has(key)) add(file, label, 'duplicate definition within headword')
      seenDefinitions.add(key)
      if (![1, 2, 3].includes(sense?.difficulty)) add(file, label, 'difficulty must be 1, 2, or 3')
      if (!String(sense?.partOfSpeech ?? '').trim()) add(file, label, 'missing part of speech')
      if (!Array.isArray(sense?.acceptedAnswers) || !sense.acceptedAnswers.length) add(file, label, 'acceptedAnswers must be a non-empty array')

      const answerTokens = new Set(tokenise(word))
      const defTokens = tokenise(definition)
      if (defTokens.some(t => answerTokens.has(t))) add(file, label, 'definition repeats the headword (possible direct circularity)')
      if (/^(initialism|acronym|abbreviation) of\b/i.test(definition)) add(file, label, 'definition describes an initialism/acronym')
      if (/^(a|an) (surname|given name|family name|place|locality|city|town|village|brand|company|organization)\b/i.test(definition)) add(file, label, 'definition appears to describe a proper name')
      if (/\b(et al\.|sp\.|genus|species|subspecies|taxon|isomer|molecule|enzyme|jurisdiction|statute)\b/i.test(definition)) add(file, label, 'definition contains a likely specialist-domain signal; review manually')
    }
  }
}

for (const p of problems) console.log(`${p.file}: ${p.word}: ${p.issue}`)
console.log(`Checked ${process.argv.length - 2} shard(s); found ${problems.length} issue(s).`)
if (problems.length) process.exitCode = 1
