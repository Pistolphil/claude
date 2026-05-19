import SwiftUI

struct ContentView: View {
    @State private var count = 0

    var body: some View {
        VStack(spacing: 24) {
            Image(systemName: "swift")
                .imageScale(.large)
                .font(.system(size: 64))
                .foregroundStyle(.tint)

            Text("Hello, iOS!")
                .font(.largeTitle)
                .bold()

            Text("You've tapped \(count) time\(count == 1 ? "" : "s")")
                .font(.headline)
                .foregroundStyle(.secondary)

            Button {
                count += 1
            } label: {
                Text("Tap me")
                    .font(.headline)
                    .padding(.horizontal, 24)
                    .padding(.vertical, 12)
            }
            .buttonStyle(.borderedProminent)

            if count > 0 {
                Button("Reset") {
                    count = 0
                }
                .buttonStyle(.bordered)
            }
        }
        .padding()
    }
}

#Preview {
    ContentView()
}
