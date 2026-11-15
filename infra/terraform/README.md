# Infrastructure (semaine 2)

Une seule VM provisionnée par Terraform, configurée par cloud-init :

1. installe Docker + Docker Compose ;
2. clone le dépôt et lance `docker compose up -d` (Ollama + MLflow) ;
3. `ollama pull qwen2.5:3b` et `ollama pull bge-m3` ;
4. enregistre un runner GitHub Actions self-hosted (label `rag-vm`) utilisé par `eval.yml`.

Fournisseur par défaut : **Oracle Cloud Free Tier**, forme `VM.Standard.A1.Flex` (4 OCPU, 24 Go).
Repli : AWS EC2 `t3.large` (crédits étudiants). Seul le fichier `main.tf` change ; le cloud-init est commun.

Groupe de sécurité : SSH (22) uniquement. L'API RAG n'est pas exposée.
