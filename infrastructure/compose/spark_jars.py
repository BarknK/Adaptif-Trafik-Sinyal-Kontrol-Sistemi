"""Fetch and verify the four Kafka JARs used with PySpark 4.0.1."""

from hashlib import sha256
from pathlib import Path
import sys
from urllib.request import urlopen

REPOSITORY = "https://repo.maven.apache.org/maven2"
JARS = (
    ("org.apache.spark", "spark-sql-kafka-0-10_2.13", "4.0.1",
     "a9c5366a61087e7e7ff903c3dc160e80b33d2ea04d365e0795cc4a58befc3a16"),
    ("org.apache.spark", "spark-token-provider-kafka-0-10_2.13", "4.0.1",
     "adaf5b803fdffc4d8d95dad73c11d26f991e590d81ce1b31aa429595aa1c4733"),
    ("org.apache.kafka", "kafka-clients", "3.9.1",
     "7568b998572d256f0b7bc0afdc1b7a2588b8b08415c62ce314c864a6851ae9d9"),
    ("org.apache.commons", "commons-pool2", "2.12.0",
     "6d3bd18df8410f3e31b031aca582cc109342358a62a2759ebd0c4cdf30d06f8b"),
)


def install(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for group, artifact, version, expected in JARS:
        filename = f"{artifact}-{version}.jar"
        url = f"{REPOSITORY}/{group.replace('.', '/')}/{artifact}/{version}/{filename}"
        with urlopen(url, timeout=30) as response:
            payload = response.read()
        if sha256(payload).hexdigest() != expected:
            raise ValueError(f"Maven artifact digest mismatch: {filename}")
        (directory / filename).write_bytes(payload)


if __name__ == "__main__":
    install(Path(sys.argv[1]))
