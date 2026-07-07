module.exports = {
  apps: [
    {
      name: 'patentpreone',
      cwd: '/home/user/公共的/dutianbo/PatentPreOne',
      script: '/home/user/miniconda3/envs/swift/bin/python3',
      args: 'app.py',
      interpreter: '',
      env: {
        OMP_NUM_THREADS: '4',
      },
      log_date_format: 'YYYY-MM-DD HH:mm:ss',
      error_file: '/home/user/公共的/dutianbo/PatentPreOne/pm2-error.log',
      out_file: '/home/user/公共的/dutianbo/PatentPreOne/pm2-out.log',
      merge_logs: true,
      max_restarts: 5,
      restart_delay: 5000,
      pid_file: '/tmp/pm2-patentpreone.pid',
    },
    {
      name: 'swift-api',
      script: '/home/user/公共的/dutianbo/llama.cpp/build/bin/llama-server',
      args: '-m /home/user/公共的/dutianbo/models/Qwen2.5-1.5B-Instruct/qwen1.5b-Q4_K_M.gguf --host 0.0.0.0 --port 8000 --threads 6 -c 8192 --temp 0.3 --repeat-penalty 1.15 --repeat-last-n 64 --batch-size 1024',
      interpreter: 'none',
      exec_mode: 'fork',
      env: {
        OMP_NUM_THREADS: '6',
        LD_LIBRARY_PATH: '/home/user/miniconda3/lib:/home/user/公共的/dutianbo/llama.cpp/build/bin',
      },
      log_date_format: 'YYYY-MM-DD HH:mm:ss',
      error_file: '/home/user/公共的/dutianbo/PatentPreOne/pm2-swift-error.log',
      out_file: '/home/user/公共的/dutianbo/PatentPreOne/pm2-swift-out.log',
      merge_logs: true,
      max_restarts: 3,
      restart_delay: 10000,
      pid_file: '/tmp/pm2-swift-api.pid',
    },
  ]
}
