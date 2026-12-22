// Times Celvet against cel-java; see ../README.md. Compiles the Java that
// `temper build -b java` generates at the repo's top along with the bench,
// as the tour does.
//
//     ./gradlew -q --no-daemon installDist
//     build/install/celvet-bench/bin/celvet-bench time PLAN WORKLOADS

plugins {
    application
}

repositories {
    mavenCentral()
}

dependencies {
    implementation("dev.cel:cel:0.16.0")
}

// Exact versions, transitive ones too, in gradle.lockfile; refresh with
// `./gradlew dependencies --write-locks`.
dependencyLocking {
    lockAllConfigurations()
}

val temperOut = file("../../temper.out/java")

sourceSets {
    main {
        java {
            for (library in listOf("temper-core", "std", "temper-regex-parser", "celvet")) {
                srcDir(temperOut.resolve("$library/src/main/java"))
            }
        }
    }
}

tasks.withType<JavaCompile> {
    options.encoding = "UTF-8"
    options.compilerArgs.add("-nowarn")
}

application {
    mainClass = "Bench"
}
