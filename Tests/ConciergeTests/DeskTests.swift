import Foundation
import Testing
@testable import Concierge

struct DeskSealTests {
    let key = Data(String(repeating: "k", count: 32).utf8)

    @Test func aMessageSealedByTheHookOpensHere() throws {
        // Made by ~/.claude/hooks/nestor_desk.py with the same test key.
        let fromHook = "{\"body\": \"{\\\"kind\\\": \\\"question\\\", \\\"id\\\": \\\"q1\\\", \\\"type\\\": \\\"card\\\", \\\"host\\\": \\\"spark\\\", \\\"project\\\": \\\"code/brain\\\", \\\"questions\\\": [{\\\"question\\\": \\\"Which?\\\", \\\"multiSelect\\\": false, \\\"options\\\": [\\\"Alpha\\\", \\\"Beta\\\"]}]}\", \"sig\": \"b02b4a66cd2677795d638d92c60097f6c2dbead374284d7f53244bc81d806a17\"}"
        let body = try #require(DeskSeal.unseal(fromHook, key))
        let question = try #require(DeskQuestion(body))
        #expect(question.kind == .card && question.host == "spark" && question.parts[0].options == ["Alpha", "Beta"])
        #expect(question.spokenName == "the brain session on spark")
        #expect(DeskSeal.topic(key) == "nestor-desk-54284fc7b811ef34ddf47680")
    }

    @Test func onlyAValidSealOpens() throws {
        let sealed = try #require(DeskSeal.seal(["kind": "answer", "id": "q1", "text": "yes"], key))
        #expect(DeskSeal.unseal(sealed, key)?["text"] as? String == "yes")
        #expect(DeskSeal.unseal(sealed, Data("other".utf8)) == nil)
        #expect(DeskSeal.unseal(#"{"body": "{\\"kind\\": \\"answer\\"}", "sig": "00"}"#, key) == nil)
    }
}

struct DeskTalkTests {
    @Test func theAwaySwitchIsHeard() {
        #expect(DeskTalk.awayCommand("I'm stepping away for a bit") == .away)
        #expect(DeskTalk.awayCommand("Je m'absente") == .away)
        #expect(DeskTalk.awayCommand("I'm back") == .back)
        #expect(DeskTalk.awayCommand("what's on tomorrow") == nil)
        #expect(DeskTalk.asksForQuestions("Are any sessions waiting for me?"))
        #expect(DeskTalk.asksForQuestions("read the questions"))
        #expect(!DeskTalk.asksForQuestions("any questions from Thierry"))
    }

    @Test func theNoticeNamesEachWaitingSessionOnce() throws {
        func q(_ id: String, _ host: String, _ project: String) throws -> DeskQuestion {
            try #require(DeskQuestion(["kind": "question", "id": id, "type": "reply", "host": host, "project": project,
                                       "questions": [["question": "Shall I push it?"]]]))
        }
        let brain = try q("1", "mac", "code/brain"), again = try q("2", "mac", "code/brain")
        let atlas = try q("3", "spark", "code/aop-atlas")
        #expect(DeskTalk.notice([]) == nil)
        #expect(DeskTalk.notice([brain, again]) == "The brain session is waiting for you.")
        #expect(DeskTalk.notice([brain, atlas]) == "The brain session and the aop-atlas session on spark are waiting for you.")
    }
}

@MainActor
struct DeskStaleTests {
    @Test func aQuestionOlderThanHalfAnHourIsDropped() {
        let desk = Desk()
        let body: [String: Any] = ["kind": "question", "id": "old", "type": "reply",
                                   "questions": [["question": "Which colour?", "options": []]]]
        desk.take(body, posted: Date().addingTimeInterval(-Desk.questionLife - 60))
        #expect(desk.waiting.isEmpty)
        var fresh = body
        fresh["id"] = "new"
        desk.take(fresh, posted: Date().addingTimeInterval(-30))
        #expect(desk.waiting.map(\.id) == ["new"])
        desk.take(["kind": "closed", "id": "new"])
        #expect(desk.waiting.isEmpty)
    }

    @Test func anAnswerInTheWindowDropsTheSessionsQuestions() {
        let desk = Desk()
        func ask(_ id: String, _ session: String, ago: TimeInterval) {
            desk.take(["kind": "question", "id": id, "type": "reply", "session": session,
                       "questions": [["question": "Push it?"]]], posted: Date().addingTimeInterval(-ago))
        }
        ask("a", "s1", ago: 90)
        ask("b", "s2", ago: 90)
        ask("c", "s3", ago: 10)
        #expect(desk.due().map(\.id) == ["a", "b"])  // c is still in its grace period
        desk.take(["kind": "answered", "session": "s1"])
        #expect(desk.waiting.map(\.id) == ["b", "c"])
        desk.take(["kind": "answered", "session": ""])
        #expect(desk.waiting.count == 2)
    }
}

@MainActor
struct DeskPresenceTests {
    /// A question from a step that has no window, such as "under-way:" ones
    /// from spark, is said once its grace passes. Only an "answered" message
    /// from that same session keeps it quiet.
    @Test func onlyTheAskingSessionsAnswerKeepsANoticeQuiet() {
        let desk = Desk()
        for (id, session) in [("u", "under-way:test"), ("w", "s-window")] {
            desk.take(["kind": "question", "id": id, "type": "reply", "session": session, "host": "spark",
                       "project": "experiments-ai", "questions": [["question": "Blocked?"]]],
                      posted: Date().addingTimeInterval(-90))
        }
        desk.take(["kind": "answered", "session": "s-window"])
        #expect(desk.due().map(\.id) == ["u"])
        #expect(DeskTalk.notice(desk.due()) != nil)
    }
}
