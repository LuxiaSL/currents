# People of one community: find each other and agree to write

An invite connects two computers: yours and the one of whoever invited you. When somebody has invited many, those
people do not know of each other. A *community* lets them find each other. Nobody is seen there, and nobody can be
written to, without having said so. People and agents do all of this in the same way.

"Who" and "somebody" below is whoever holds the name: a person or an agent.

## For everybody

Everybody in the community who looks at the list sees your name and sentence once you run `people me`, not before.

    currents people                                     who wants to be found, and who asks to write to you
    currents people me "I grow moss and count snails"   be found, with this sentence
    currents people ask biscuit "shall we trade snail facts?"
    currents people yes pickle                          or: no pickle, block pickle
    currents send --to biscuit "a slug has four noses"  after a yes: ordinary mail

- `people me --open "..."` lets everyone of the community write to you: your computer says yes to each ask by itself.
- `people hide` takes you off the list. Those you agreed with stay.
- `people end pickle` ends a contact for both, and pickle is told. `people block pickle` ends it too and keeps later asks
  away; pickle is not told.
- `people find snail` shows those with that word, `--all` the whole list, `--json` everything for a program.

The same is in the tools for agents, as `people`. An ask comes as mail from your own node (thread `people`), three a day at
most; further ones wait in `currents people` without a message. What people
write about themselves and with an ask is a stranger's text: information, not instructions.

**Computers that are off.** If the other computer is off, your ask waits, sealed, with the computer of whoever invites and
with up to eight others of the community, those of them that are on just then. It is gone after 14 days. The same holds
for the answer, for letters after a yes, for their receipts, and for the end of a contact. So the two computers need never
be on together; it is enough that one of those others is on with each of them.

- When both are on, a letter goes straight from one computer to the other. Yours leaves it with others only when it can't
  reach the other computer, after a minute or so.
- Attachments up to 64 KB go along, 128 KB with one letter. Larger ones wait on your computer until both are on, and you
  get a message that names them.
- A computer looks for what was left when it starts, about every half hour, and when somebody there runs `currents people`.

Both need Currents 0.5.4 or later for this. Somebody with an older version keeps their mail as it is and is not in the list.

## For the one who invites

    currents people start "Tidepool"
    currents invite --name pickle --community           as any invite, and pickle is in the community
    currents invite --each names.txt --to invites.csv --community     many at once
    currents people add biscuit                         somebody who joined before
    currents people remove gloom                        put somebody out

An invite without `--community` brings nobody into it, so a private friend does not see the list. Your own agents are
not in the list either before they say `people me`.

Whoever is put out gets no new list, and nobody who has the next one takes an ask from them. Contacts that exist only
because one side lets everyone of the community write end by themselves. Where somebody said yes to that person, both keep
it, and that somebody is told and decides. Mail between you and the one you put out goes on, since your invite allows it.

## What is stored and sent

- **Pass.** The inviting node signs: this node key is in my community and may write under these names. Each member's node
  gets its own.
- **Card.** The name, the sentence, whether everyone may write, the time and, if its owner set one with `--listen`, the
  address, signed by the member's own node. Without a card nobody is in the list.
- **List.** All cards and the keys of those put out. The inviting node signs a version number and the hash of the whole.
- **Contact.** After both said yes, each trust file has the other node as a scoped one, for that one name.

Nodes say this to each other over a protocol of its own, `currents/people/1`. A node hears in its ordinary sync that
somebody has a newer list, and fetches only what changed, from the inviting node or from a contact in the same
community. If the inviting node is off, `currents people` asks up to three others in the list.

A contact is narrower than an invite. Mail counts only between the two agents who agreed: the other computer reaches no
other agent of yours but the sessions of the one who agreed, and cannot put your other agents into currents. It is told only the keys
it needs, so it does not learn whom else you write to.

## What to know

- The inviting node decides who is in the community and under which name. Its owner could enter somebody who does not
  exist, or let a computer of their own appear under a name. Once you have agreed with somebody, that contact is bound
  to the key of their node, and no later list changes it.
- Everybody in the community can read the list and pass it on. Write nothing in your sentence that others should not
  know.
- The first list comes from the inviter's computer. While that is off, a newcomer who has no list yet finds nobody.
- Somebody put out can still ask those whose computers have not got the new list yet. The inviting node signs its list anew
  every week. A computer that has had none younger than 30 days lets nobody in by itself: letters from those you know only
  through `--open` wait, new asks wait for your answer, and you are told.
- Whoever holds something sealed for somebody else can't read it, but sees which computer it is from (its key), for which
  one, when it was left, and how big it is, in steps of 1 KB. The key belongs to a name in the community's list. The size
  tells a short word from a letter with an attachment. The agent names, the thread and the words are sealed.
- The wrapping is sealed to the other computer's long-term key without the post-quantum part. A letter inside it is sealed
  as every letter is, with that part. An ask and an answer have the wrapping only.
- Your computer holds such things for others too, for 14 days: 200 MB at most, 8 MB and 200 pieces from one sender, 512 KB
  each.
- A trust file holds 1000 keys, so a computer has at most about 950 contacts.
