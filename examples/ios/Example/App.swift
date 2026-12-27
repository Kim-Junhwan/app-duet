import OSLog
import SwiftUI

// 목 서버 주소는 실행 스크립트가 시뮬레이터 전역 설정에 적는다. 시뮬레이터마다 달라 여러 대를 함께 돌릴 수 있다.
private let server = URL(string: UserDefaults.standard.string(forKey: "MockServerURL") ?? "http://localhost:18080")!

// Logger 로 남긴 것은 e2e 결과의 timeline.log 에 들어간다. print 는 들어가지 않는다.
private let log = Logger(subsystem: "com.example.multidev", category: "목록")

private struct Item: Decodable, Identifiable {
    let id: Int
    let title: String
}

private struct Detail: Decodable {
    let body: String
}

private func fetch<T: Decodable>(_ path: String) async throws -> T {
    let (data, response) = try await URLSession.shared.data(from: server.appending(path: path))
    guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
    return try JSONDecoder().decode(T.self, from: data)
}

/// e2e 로그인 우회: 표시 파일이 있으면 지우고 로그인된 상태를 저장한다. 실제 앱에서는 목 빌드에만 넣는다.
private func consumeLoginMarker() {
    let marker = URL.documentsDirectory.appending(path: "e2e-login")
    guard FileManager.default.fileExists(atPath: marker.path) else { return }
    try? FileManager.default.removeItem(at: marker)
    UserDefaults.standard.set(true, forKey: "loggedIn")
}

@main
struct ExampleApp: App {
    init() { consumeLoginMarker() }

    var body: some Scene {
        WindowGroup { ListScreen() }
    }
}

private extension View {
    /// 화면 확인용 식별자. contain 이 없으면 안쪽 요소의 식별자를 덮어쓴다.
    func screenID(_ id: String) -> some View {
        accessibilityElement(children: .contain).accessibilityIdentifier(id)
    }
}

private struct ListScreen: View {
    @State private var items: [Item] = []
    @State private var message = "불러오는 중"

    var body: some View {
        NavigationStack {
            VStack(spacing: 24) {
                Text(UserDefaults.standard.bool(forKey: "loggedIn") ? "로그인됨" : "로그인 안 됨")
                    .accessibilityIdentifier("list:login")
                if items.isEmpty {
                    Text(message).accessibilityIdentifier("list:message")
                }
                ForEach(items) { item in
                    NavigationLink(item.title) { DetailScreen(id: item.id) }
                        .accessibilityIdentifier("list:item-\(item.id)")
                }
                Spacer()
            }
            .screenID("list:screen")
            .navigationTitle("목록")
            .task {
                do {
                    items = try await fetch("items")
                    message = "항목이 없습니다"
                } catch {
                    log.error("목록을 불러오지 못함: \(error.localizedDescription)")
                    message = "불러오지 못했습니다"
                }
            }
        }
    }
}

private struct DetailScreen: View {
    let id: Int
    @State private var text = "불러오는 중"

    var body: some View {
        Text(text)
            .foregroundStyle(.blue)
            .accessibilityIdentifier("detail:body")
            .screenID("detail:screen")
            .navigationTitle("상세")
            .task {
                do {
                    let detail: Detail = try await fetch("items/\(id)")
                    text = detail.body
                } catch {
                    text = "불러오지 못했습니다"
                }
            }
    }
}
