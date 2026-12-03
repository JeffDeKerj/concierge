import Foundation

/// What Nestor says about sessions waiting for the owner, and the away switch.
/// Nestor only says that a session is waiting: the owner answers in the
/// session's own window (owner, 2026-12-02). Pure, for tests.
enum DeskTalk {
    enum AwayCommand: Equatable { case away, back }

    // MARK: Away switch and asking for the questions

    static func awayCommand(_ heard: String) -> AwayCommand? {
        let words = plain(heard)
        guard words.split(separator: " ").count <= 7 else { return nil }
        let away = ["stepping away", "i'm going out", "i am going out", "heading out", "i'm away", "i am away",
                    "away mode", "leaving the desk", "leaving my desk", "je m'absente", "je sors", "je pars"]
        let back = ["i'm back", "i am back", "back at my desk", "back at the desk", "away mode off",
                    "je suis de retour", "je suis revenu", "me revoila"]
        if back.contains(where: { words.contains($0) }) { return .back }
        if away.contains(where: { words.contains($0) }) { return .away }
        return nil
    }

    /// "Any questions waiting?", "read the questions" and the like.
    static func asksForQuestions(_ heard: String) -> Bool {
        let words = plain(heard)
        guard words.split(separator: " ").count <= 10 else { return false }
        return ["questions waiting", "waiting questions", "read the questions", "session questions",
                "sessions asking", "sessions waiting", "questions from my sessions", "questions en attente"]
            .contains { words.contains($0) }
    }

    // MARK: Saying which sessions wait

    /// Input this recent means the owner is at the Mac and can see the window.
    static let presentWithin: TimeInterval = 120

    static func ownerAtMac(idle: TimeInterval) -> Bool { idle < presentWithin }

    /// "The brain session is waiting for you." or "The brain session and the
    /// atlas session on spark are waiting for you." Each session named once.
    static func notice(_ questions: [DeskQuestion]) -> String? {
        var names: [String] = []
        for q in questions where !names.contains(q.spokenName) { names.append(q.spokenName) }
        guard let first = names.first else { return nil }
        let listed = names.count == 1 ? first
            : names.dropLast().joined(separator: ", ") + " and " + names[names.count - 1]
        let said = listed.prefix(1).uppercased() + listed.dropFirst()
        return said + (names.count == 1 ? " is" : " are") + " waiting for you."
    }

    private static func plain(_ text: String) -> String {
        Phrases.plain(text).replacingOccurrences(of: ",", with: "")
    }
}
