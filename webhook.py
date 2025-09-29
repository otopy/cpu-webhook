from flask import Flask, request, jsonify
import jsonpatch
import os
import logging

app = Flask(__name__)

# Конфигурация из переменных окружения (будет задана из ConfigMap и Secret)
CONFIG_NAMESPACES = os.getenv('TARGET_NAMESPACES', '').split(',')
CPU_REQUEST = os.getenv('CPU_REQUEST', '100m')

@app.route('/mutate', methods=['POST'])
def mutate():
    admission_request = request.get_json()
    uid = admission_request["request"]["uid"]
    object_meta = admission_request["request"]["object"]["metadata"]
    namespace = object_meta.get("namespace", "")
    kind = admission_request["request"]["kind"]["kind"]
    name = object_meta.get("name", "unknown")

    logging.info(f"Processing {kind}/{name} in namespace '{namespace}'")

    # Игнорируем системные неймспейсы и нецелевые неймспейсы
    if namespace in ['kube-system', 'kube-node-lease'] or namespace not in CONFIG_NAMESPACES:
        logging.info(f"Ignoring namespace '{namespace}'. No mutation applied.")
        return admission_response(True, uid, "Ignored: not a target namespace")

    # Проверяем, является ли ресурс Pod'ом или его владельцем является контроллер (например, Deployment)
    # Admission webhook для Pod-ов также перехватывает создание Pod-ов из высших ресурсов.
    if kind not in ['Pod']:
        # Для безопасности можно также обрабатывать только Pod'ы, так как именно они содержат spec контейнеров.
        return admission_response(True, uid, f"No mutation for resource type: {kind}")

    containers = admission_request["request"]["object"]["spec"].get("containers", [])
    init_containers = admission_request["request"]["object"]["spec"].get("initContainers", [])

    patches = []

    # Функция для создания патчей для списка контейнеров
    def create_cpu_patch(containers, path_prefix):
        container_patches = []
        for idx, container in enumerate(containers):
            resources = container.get('resources', {})
            requests = resources.get('requests', {})

            # Путь к полю cpu.request в формате JSON Patch
            cpu_request_path = f"/spec/{path_prefix}/{idx}/resources/requests/cpu"

            # Всегда устанавливаем значение CPU_REQUEST, перезаписывая существующее или создавая новое.
            container_patches.append({
                "op": "replace" if requests.get('cpu') else "add",
                "path": cpu_request_path,
                "value": CPU_REQUEST
            })
        return container_patches

    patches.extend(create_cpu_patch(containers, "containers"))
    patches.extend(create_cpu_patch(init_containers, "initContainers"))

    if patches:
        logging.info(f"Mutating {kind}/{name}: Setting CPU requests to {CPU_REQUEST}")
        return admission_response(True, uid, "CPU request mutation applied", json_patch=patches)
    else:
        return admission_response(True, uid, "No mutation required")

def admission_response(allowed, uid, message, json_patch=None):
    response = {
        "apiVersion": "admission.k8s.io/v1",
        "kind": "AdmissionReview",
        "response": {
            "allowed": allowed,
            "uid": uid,
            "status": {"message": message}
        }
    }
    if json_patch is not None:
        response["response"]["patchType"] = "JSONPatch"
        response["response"]["patch"] = json.dumps(json_patch)
    return jsonify(response)

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    # Важно: запускаем на порту 443 внутри Pod'а и используем TLS
    app.run(host='0.0.0.0', port=443, ssl_context=('/certs/tls.crt', '/certs/tls.key'))